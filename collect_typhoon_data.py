#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
collect_typhoon_data.py  (v1.1)

서북태평양(WP) 태풍의 예측 자료(a-deck)와 실황 경로(b-deck)를
UCAR TCGP(Tropical Cyclone Guidance Project)에서 내려받아
비교 사이트용 JSON 으로 정리합니다. 표준 라이브러리만 사용합니다 (Python 3.7 이상).

1) 자동 수집용 (GitHub Actions 가 이 방식으로 실행)

      python collect_typhoon_data.py --year 2026 --out data/2026 --split

   data/2026/index.json        태풍 목록 (이름, 기간, 최대강도, 모델별 예측 수)
   data/2026/wp012026.json ... 태풍별 자료
   data/2026/summary.txt       사람이 읽는 요약표
   data/2026/status.json       마지막 확인 날짜
   끝난 태풍(마지막 자료가 --active-days 일보다 오래됨)은 다시 받지 않습니다.

2) 수동 실행용 (PC 에서 한 번에 받아 zip 으로 묶기)

      python collect_typhoon_data.py

   typhoon_data/typhoon_2026_wp_bundle.zip 이 만들어집니다.

옵션
      --year 2026            대상 연도
      --refresh              끝난 태풍 / 이미 받은 원본도 전부 다시 내려받기
      --raw-dir 폴더         이미 내려받은 .dat 파일이 있는 폴더 (다운로드 생략)
      --include-ensembles    앙상블 개별 멤버(AP01, EE01 등)까지 포함
      --zip-raw              (수동 실행) 원본 a-deck 도 zip 에 포함

종료 코드: 0 정상 / 1 서버 접속 실패 / 2 해당 연도 태풍 없음

자료 출처: https://hurricanes.ral.ucar.edu/  (UCAR/NCAR RAL TCGP)
이 자료의 이용에는 UCAR 이용약관이 적용됩니다. 사이트에 출처를 표기해 주세요.
"""

from __future__ import print_function

import argparse
import datetime
import gzip
import io
import json
import os
import re
import sys
import time
import zipfile

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
except ImportError:  # pragma: no cover
    sys.exit("Python 3 이 필요합니다.")

VERSION = "1.1"
DEFAULT_HOST = "hurricanes.ral.ucar.edu"
USER_AGENT = "typhoon-compare-collector/%s (research use; python-urllib)" % VERSION

# 앙상블 개별 멤버 ID (예: AP01, AC00, EE23, CP07, NP11, UE05)
ENSEMBLE_MEMBER_RE = re.compile(r"^[A-Z]{2}\d{2}$")
VALID_LINE_RE = re.compile(r"^\s*[A-Z]{2}\s*,\s*\d{2}\s*,\s*\d{10}\s*,")

# 요약 파일에 붙이는 설명 (확실한 것만. 없는 ID 는 그대로 표시)
TECH_NOTES = {
    "BEST": "실황 경로 (best track / working best track)",
    "CARQ": "JTWC 실시간 분석값",
    "JTWC": "JTWC 공식 예보",
    "WRNG": "JTWC 경보 (공식 예보)",
    "HFSA": "NOAA HAFS-A",
    "HFAI": "NOAA HAFS-A (보간)",
    "HFSB": "NOAA HAFS-B",
    "HFBI": "NOAA HAFS-B (보간)",
    "HWRF": "NOAA HWRF",
    "HWFI": "NOAA HWRF (보간)",
    "HMON": "NOAA HMON",
    "HMNI": "NOAA HMON (보간)",
    "AVNO": "NOAA GFS",
    "AVNI": "NOAA GFS (보간)",
    "AEMN": "NOAA GEFS 앙상블 평균",
    "AEMI": "NOAA GEFS 앙상블 평균 (보간)",
    "ECMF": "ECMWF",
    "EMX": "ECMWF",
    "EEMN": "ECMWF 앙상블 평균",
    "EGRR": "영국 UKMO",
    "UKM": "영국 UKMO",
    "CMC": "캐나다 CMC",
    "CEMN": "캐나다 CMC 앙상블 평균",
    "NVGM": "미 해군 NAVGEM",
    "NGX": "미 해군 NAVGEM",
    "CTCX": "미 해군 COAMPS-TC (GFS 경계)",
    "COTC": "미 해군 COAMPS-TC",
    "JGSM": "일본 JMA GSM",
    "SHIP": "SHIPS (통계 강도)",
    "DSHP": "Decay-SHIPS (통계 강도)",
    "LGEM": "LGEM (통계 강도)",
}


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def say(msg=""):
    """콘솔 인코딩 문제로 멈추지 않도록 안전하게 출력."""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"))
    sys.stdout.flush()


# --------------------------------------------------------------------------
# 다운로드
# --------------------------------------------------------------------------

def fetch(url, timeout=60, retries=2):
    """URL 내용을 bytes 로 반환. 404 는 None. 그 외 실패는 예외."""
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            resp = urlopen(req, timeout=timeout)
            data = resp.read()
            resp.close()
            return data
        except HTTPError as e:
            if e.code in (403, 404, 410):
                return None
            last_err = e
        except (URLError, OSError) as e:
            last_err = e
        time.sleep(1.5 * (attempt + 1))
    raise last_err


def to_text(data):
    """gzip 이면 풀고, 텍스트로 변환."""
    if data[:2] == b"\x1f\x8b":
        data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
    return data.decode("ascii", "replace")


def looks_like_atcf(text):
    for line in text.splitlines()[:50]:
        if VALID_LINE_RE.match(line):
            return True
    return False


def candidate_urls(base, kind, basin, num, year):
    """한 태풍의 a-deck('a') 또는 b-deck('b') 후보 주소들 (앞에서부터 시도)."""
    b = basin.lower()
    fn = "%s%s%02d%d.dat" % (kind, b, num, year)
    sid = "%s%02d%d" % (b, num, year)
    open_dir = "adecks_open" if kind == "a" else "bdecks_open"
    return [
        "%s/realtime/plots/northwestpacific/%d/%s/%s" % (base, year, sid, fn),
        "%s/repository/data/%s/%d/%s" % (base, open_dir, year, fn),
        "%s/repository/data/%s/%s" % (base, open_dir, fn),
        "%s/repository/data/%s/%d/%s.gz" % (base, open_dir, year, fn),
    ]


def pick_base(host):
    """https 가 되면 https, 인증서/접속 문제면 http 로."""
    errors = []
    for scheme in ("https", "http"):
        base = "%s://%s" % (scheme, host)
        try:
            data = fetch(base + "/repository/data/", timeout=30, retries=0)
            if data is not None:
                return base, errors
            errors.append("%s: 응답 없음(404)" % base)
        except Exception as e:  # noqa
            errors.append("%s: %s" % (base, e))
    return None, errors


def download_deck(base, kind, basin, num, year, raw_dir, refresh):
    """원본 파일을 raw_dir 에 저장하고 (텍스트, 받은 주소) 반환. 없으면 (None, None)."""
    fn = "%s%s%02d%d.dat" % (kind, basin.lower(), num, year)
    path = os.path.join(raw_dir, fn)
    if os.path.exists(path) and os.path.getsize(path) > 0 and not refresh:
        with open(path, "r", encoding="ascii", errors="replace") as f:
            return f.read(), "cache"
    for url in candidate_urls(base, kind, basin, num, year):
        data = fetch(url)
        time.sleep(0.3)
        if not data:
            continue
        text = to_text(data)
        if not looks_like_atcf(text):
            continue
        with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
            f.write(text)
        return text, url
    return None, None


# --------------------------------------------------------------------------
# ATCF 파싱
# --------------------------------------------------------------------------

def parse_coord(s):
    """'253N' -> 25.3, '1419E' -> 141.9, '1795W' -> -179.5"""
    s = s.strip().upper()
    if len(s) < 2 or s[-1] not in "NSEW":
        return None
    try:
        val = int(s[:-1]) / 10.0
    except ValueError:
        return None
    if s[-1] in "SW":
        val = -val
    return val


def to_int(s):
    try:
        return int(s.strip())
    except (ValueError, AttributeError):
        return None


def clean_point(f):
    """ATCF 한 줄(필드 목록)에서 [위도, 동경(0-360), 최대풍속kt, 중심기압hPa] 추출."""
    lat = parse_coord(f[6])
    lon = parse_coord(f[7])
    if lat is None or lon is None:
        return None
    if lat == 0 and lon == 0:
        return None
    if not (-90 <= lat <= 90):
        return None
    if lon < 0:
        lon += 360.0
    vmax = to_int(f[8]) if len(f) > 8 else None
    mslp = to_int(f[9]) if len(f) > 9 else None
    if vmax is not None and not (0 < vmax <= 250):
        vmax = None
    if mslp is not None and not (850 <= mslp <= 1100):
        mslp = None
    return [round(lat, 1), round(lon, 1), vmax, mslp]


def good_name(s):
    s = s.strip().upper()
    if not s or s in ("INVEST", "NONAME", "UNNAMED", "NAMELESS"):
        return None
    if not re.match(r"^[A-Z][A-Z\-' ]*$", s):
        return None
    return s


def split_line(line):
    f = [x.strip() for x in line.split(",")]
    if len(f) < 8:
        return None
    if not (len(f[2]) == 10 and f[2].isdigit()):
        return None
    return f


def parse_adeck(text, include_ens=False):
    """a-deck -> (예측 dict, CARQ 분석 dict, 이름, 제외된 앙상블 ID 집합)

    예측:  { tech: { 초기시각: { 예측시간: [lat, lon, vmax, mslp] } } }
    CARQ:  { 시각: [lat, lon, vmax, mslp] }
    """
    fcst = {}
    carq = {}
    name = None
    skipped = set()
    for line in text.splitlines():
        f = split_line(line)
        if f is None:
            continue
        tech = f[4].upper()
        tau = to_int(f[5])
        if not tech or tau is None:
            continue
        if tech == "CARQ":
            if len(f) > 27:
                nm = good_name(f[27])
                if nm:
                    name = nm
            if tau != 0:
                continue
            pt = clean_point(f)
            if pt and f[2] not in carq:
                carq[f[2]] = pt
            continue
        if tech == "BEST" or tau < 0:
            continue
        if not include_ens and ENSEMBLE_MEMBER_RE.match(tech):
            skipped.add(tech)
            continue
        pt = clean_point(f)
        if pt is None:
            continue
        by_init = fcst.setdefault(tech, {}).setdefault(f[2], {})
        if tau not in by_init:  # 34/50/64kt 반복 줄은 첫 줄만 사용
            by_init[tau] = pt
    return fcst, carq, name, skipped


def parse_bdeck(text):
    """b-deck -> ([[시각, lat, lon, vmax, mslp, 등급], ...], 이름)"""
    seen = {}
    name = None
    for line in text.splitlines():
        f = split_line(line)
        if f is None:
            continue
        if f[4].upper() != "BEST":
            continue
        pt = clean_point(f)
        if pt is None:
            continue
        key = f[2]
        minutes = to_int(f[3])
        if minutes:
            key = "%s%02d" % (f[2], minutes)
        if key not in seen:
            grade = f[10].upper() if len(f) > 10 else ""
            seen[key] = [key] + pt + [grade or None]
        if len(f) > 27:
            nm = good_name(f[27])
            if nm:
                name = nm
    return [seen[k] for k in sorted(seen)], name


# --------------------------------------------------------------------------
# 정리
# --------------------------------------------------------------------------

def build_storm(basin, num, year, atext, btext, include_ens):
    fcst, carq, aname, skipped = ({}, {}, None, set())
    if atext:
        fcst, carq, aname, skipped = parse_adeck(atext, include_ens)
    best, bname = ([], None)
    if btext:
        best, bname = parse_bdeck(btext)

    fc_out = {}
    for tech in sorted(fcst):
        inits = {}
        for init in sorted(fcst[tech]):
            taus = fcst[tech][init]
            # 분석시각(0h)만 있는 예측은 의미가 없으므로 제외
            if max(taus) <= 0:
                continue
            inits[init] = [[t] + taus[t] for t in sorted(taus)]
        if inits:
            fc_out[tech] = inits

    storm = {
        "id": "%s%02d%d" % (basin.upper(), num, year),
        "num": num,
        "name": bname or aname or ("%s%02d" % (basin.upper(), num)),
        "best": best,
        "carq": [[k] + carq[k] for k in sorted(carq)],
        "fcst": fc_out,
    }
    return storm, skipped


def storm_period(storm):
    times = [r[0][:10] for r in storm["best"]] or [r[0][:10] for r in storm["carq"]]
    if not times:
        for tech in storm["fcst"]:
            times.extend(storm["fcst"][tech].keys())
    if not times:
        return None, None
    return min(times), max(times)


def storm_last_time(storm):
    """실황/분석/예측 초기시각 중 가장 늦은 시각 (YYYYMMDDHH)."""
    times = [r[0][:10] for r in storm.get("best", [])]
    times += [r[0][:10] for r in storm.get("carq", [])]
    for inits in storm.get("fcst", {}).values():
        if inits:
            times.append(max(inits))
    return max(times) if times else None


def is_recent(storm, days):
    last = storm_last_time(storm)
    if not last:
        return True
    try:
        t = datetime.datetime.strptime(last, "%Y%m%d%H").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return True
    return (utc_now() - t) <= datetime.timedelta(days=days)


def track_values(storm, col):
    v = [r[col] for r in storm["best"] if r[col]] or [r[col] for r in storm["carq"] if r[col]]
    return v


def index_entry(storm, fname, active_days):
    t0, t1 = storm_period(storm)
    v = track_values(storm, 3)
    p = track_values(storm, 4)
    return {
        "id": storm["id"],
        "num": storm["num"],
        "name": storm["name"],
        "start": t0,
        "end": t1,
        "peak_vmax": max(v) if v else None,
        "min_mslp": min(p) if p else None,
        "n_track": len(storm["best"]) or len(storm["carq"]),
        "track_source": "best" if storm["best"] else "carq",
        "techs": dict((tech, len(storm["fcst"][tech])) for tech in sorted(storm["fcst"])),
        "active": is_recent(storm, active_days),
        "file": fname,
    }


def make_meta(basin, year, include_ens):
    return {
        "basin": basin,
        "year": year,
        "source": "UCAR/NCAR RAL Tropical Cyclone Guidance Project (TCGP), ATCF a-deck/b-deck",
        "source_url": "https://hurricanes.ral.ucar.edu/",
        "units": {"lat": "deg N", "lon": "deg E (0-360)", "vmax": "kt (1-min)", "mslp": "hPa"},
        "format": {
            "best": "[time, lat, lon, vmax, mslp, grade]",
            "carq": "[time, lat, lon, vmax, mslp]",
            "fcst": "{tech: {init_time: [[tau_h, lat, lon, vmax, mslp], ...]}}",
        },
        "ensemble_members_included": bool(include_ens),
        "script_version": VERSION,
    }


def dump_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=True)
        f.write("\n")


def write_summary(path, storms, skipped_all, year, basin, sources, stable=False):
    """stable=True 이면 실행할 때마다 바뀌는 내용(시각, 받은 주소)을 뺍니다."""
    techs = {}
    for s in storms:
        for tech, inits in s["fcst"].items():
            d = techs.setdefault(tech, {"storms": 0, "cycles": 0, "maxtau": 0,
                                        "has_v": False, "has_p": False})
            d["storms"] += 1
            d["cycles"] += len(inits)
            for rows in inits.values():
                d["maxtau"] = max(d["maxtau"], rows[-1][0])
                if any(r[3] for r in rows):
                    d["has_v"] = True
                if any(r[4] for r in rows):
                    d["has_p"] = True

    lines = []
    lines.append("태풍 예측 자료 수집 요약  (collect_typhoon_data.py v%s)" % VERSION)
    if not stable:
        lines.append("생성 시각(UTC): %s" % utc_now().strftime("%Y-%m-%d %H:%M"))
    lines.append("대상: %d년 %s,  태풍 %d개" % (year, basin, len(storms)))
    lines.append("")
    lines.append("[태풍별]")
    lines.append("%-10s %-12s %-23s %7s %6s %6s %6s" %
                 ("ID", "이름", "기간(UTC)", "최대kt", "실황", "모델수", "예측수"))
    for s in storms:
        t0, t1 = storm_period(s)
        period = "%s~%s" % (t0, t1) if t0 else "-"
        ncyc = sum(len(v) for v in s["fcst"].values())
        v = track_values(s, 3)
        lines.append("%-10s %-12s %-23s %7s %6d %6d %6d" %
                     (s["id"], s["name"][:12], period, max(v) if v else "-",
                      len(s["best"]) or len(s["carq"]), len(s["fcst"]), ncyc))
    lines.append("")
    lines.append("[모델/기관(tech ID)별]  예측수 = 초기시각 개수")
    lines.append("%-6s %6s %7s %7s %4s %4s  %s" %
                 ("ID", "태풍수", "예측수", "최장h", "풍속", "기압", "설명"))
    for tech in sorted(techs, key=lambda k: (-techs[k]["cycles"], k)):
        d = techs[tech]
        lines.append("%-6s %6d %7d %7d %4s %4s  %s" %
                     (tech, d["storms"], d["cycles"], d["maxtau"],
                      "O" if d["has_v"] else "-", "O" if d["has_p"] else "-",
                      TECH_NOTES.get(tech, "")))
    lines.append("")
    if not stable:
        if skipped_all:
            lines.append("[제외한 앙상블 멤버 ID %d종] (--include-ensembles 로 포함 가능)" % len(skipped_all))
            lines.append(" ".join(sorted(skipped_all)))
            lines.append("")
        lines.append("[받은 주소]")
        for fn in sorted(sources):
            lines.append("%s  <-  %s" % (fn, sources[fn]))
    with open(path, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return techs


# --------------------------------------------------------------------------
# 실행
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="태풍 a-deck/b-deck 수집 -> 사이트용 JSON")
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--basin", default="WP", help="현재 WP(서북태평양)만 지원")
    ap.add_argument("--out", default="typhoon_data", help="출력 폴더")
    ap.add_argument("--split", action="store_true",
                    help="태풍별 JSON + index.json 으로 저장 (자동 수집용)")
    ap.add_argument("--active-days", type=int, default=10,
                    help="--split: 마지막 자료가 이 일수보다 오래된 태풍은 다시 받지 않음")
    ap.add_argument("--raw-dir", default=None, help="이미 내려받은 .dat 폴더 (다운로드 생략)")
    ap.add_argument("--refresh", action="store_true", help="전부 다시 내려받기")
    ap.add_argument("--include-ensembles", action="store_true", help="앙상블 개별 멤버 포함")
    ap.add_argument("--zip-raw", action="store_true", help="원본 a-deck 도 zip 에 포함")
    ap.add_argument("--max-num", type=int, default=49, help="확인할 최대 태풍 번호")
    ap.add_argument("--stop-after", type=int, default=4,
                    help="연속으로 이만큼 번호가 비면 탐색 종료")
    ap.add_argument("--host", default=DEFAULT_HOST, help=argparse.SUPPRESS)
    args = ap.parse_args()

    basin = args.basin.upper()
    if basin != "WP":
        sys.exit("이 버전은 WP(서북태평양)만 지원합니다.")
    year = args.year

    out_dir = os.path.abspath(args.out)
    offline = args.raw_dir is not None
    raw_dir = os.path.abspath(args.raw_dir) if offline else os.path.join(out_dir, "raw")
    if offline and not os.path.isdir(raw_dir):
        sys.exit("--raw-dir 폴더를 찾을 수 없습니다: %s" % raw_dir)
    for d in (out_dir, raw_dir):
        if not os.path.isdir(d):
            os.makedirs(d)

    say("=== %d년 %s 태풍 예측 자료 수집 ===" % (year, basin))
    base = None
    if not offline:
        base, errs = pick_base(args.host)
        if base is None:
            say("")
            say("[실패] UCAR 서버에 접속하지 못했습니다.")
            for e in errs:
                say("   - " + e)
            say("")
            say("확인해 볼 것:")
            say(" 1) 브라우저에서 https://%s/repository/data/ 가 열리는지" % args.host)
            say(" 2) 기관 네트워크라면 프록시 설정 (예: set HTTPS_PROXY=http://프록시주소:포트)")
            say(" 3) 열리는데 스크립트만 안 되면, 위 오류 문구를 Claude 에게 그대로 알려 주세요")
            sys.exit(1)
        say("서버: %s" % base)

    storms = []       # 전체 (기존 유지분 포함)
    rebuilt = []      # 이번에 새로 만든 것
    skipped_all = set()
    sources = {}
    misses = 0
    errors = 0
    for num in range(1, args.max_num + 1):
        per_name = "%s%02d%d.json" % (basin.lower(), num, year)
        per_path = os.path.join(out_dir, per_name)
        existing = None
        if args.split and os.path.exists(per_path):
            try:
                with open(per_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except (ValueError, OSError):
                existing = None

        # 끝난 태풍은 그대로 둔다
        if (existing and not args.refresh and not offline
                and not is_recent(existing, args.active_days)):
            storms.append(existing)
            misses = 0
            continue

        try:
            if offline:
                atext = btext = None
                for kind in ("a", "b"):
                    fn = "%s%s%02d%d.dat" % (kind, basin.lower(), num, year)
                    for cand in (fn, fn + ".gz"):
                        p = os.path.join(raw_dir, cand)
                        if os.path.exists(p):
                            with open(p, "rb") as f:
                                t = to_text(f.read())
                            if kind == "a":
                                atext = t
                            else:
                                btext = t
                            sources[fn] = p
                            break
            else:
                refresh = args.refresh or args.split
                atext, asrc = download_deck(base, "a", basin, num, year, raw_dir, refresh)
                btext, bsrc = (None, None)
                if atext:
                    btext, bsrc = download_deck(base, "b", basin, num, year, raw_dir, refresh)
                if asrc:
                    sources["a%s%02d%d.dat" % (basin.lower(), num, year)] = asrc
                if bsrc:
                    sources["b%s%02d%d.dat" % (basin.lower(), num, year)] = bsrc
        except Exception as e:  # 네트워크 오류 등
            errors += 1
            say("[%02d] 오류: %s  (이번에는 건너뜀. 다음 실행 때 다시 받습니다)" % (num, e))
            if existing:
                storms.append(existing)
            misses = 0
            continue

        if not atext and not btext:
            if existing:          # 서버에서 잠시 안 보여도 기존 자료는 유지
                storms.append(existing)
                misses = 0
                continue
            misses += 1
            if not offline and misses >= args.stop_after and storms:
                break
            if not offline and misses >= 8:
                break
            continue
        misses = 0

        storm, skipped = build_storm(basin, num, year, atext, btext, args.include_ensembles)
        skipped_all |= skipped
        storms.append(storm)
        rebuilt.append((per_path, storm))
        ncyc = sum(len(v) for v in storm["fcst"].values())
        say("[%02d] %-10s %-12s 실황 %3d개 | 모델 %3d종 | 예측 %5d개%s" % (
            num, storm["id"], storm["name"][:12], len(storm["best"]) or len(storm["carq"]),
            len(storm["fcst"]), ncyc, "" if btext else "  (b-deck 없음: CARQ 분석값 사용)"))

    if not storms:
        say("")
        say("%d년 %s 태풍 파일을 찾지 못했습니다 (아직 태풍이 없거나 주소가 바뀌었을 수 있음)." % (year, basin))
        if base:
            say("확인용 주소: " + candidate_urls(base, "a", basin, 1, year)[0])
        sys.exit(2)

    meta = make_meta(basin, year, args.include_ensembles)

    # ---------------- 자동 수집용: 태풍별 파일 ----------------
    if args.split:
        for per_path, storm in rebuilt:
            dump_json(per_path, storm)
        index = {
            "meta": meta,
            "storms": [index_entry(s, "%s%02d%d.json" % (basin.lower(), s["num"], year),
                                   args.active_days) for s in storms],
        }
        dump_json(os.path.join(out_dir, "index.json"), index)
        dump_json(os.path.join(out_dir, "status.json"), {
            "last_checked_utc": utc_now().strftime("%Y-%m-%d"),
            "n_storms": len(storms),
            "script_version": VERSION,
        })
        techs = write_summary(os.path.join(out_dir, "summary.txt"), storms, skipped_all,
                              year, basin, sources, stable=True)
        say("")
        say("=== 완료 ===")
        say("태풍 %d개 (이번에 갱신 %d개, 기존 유지 %d개), 모델/기관 %d종%s" % (
            len(storms), len(rebuilt), len(storms) - len(rebuilt), len(techs),
            (", 오류 %d건" % errors) if errors else ""))
        say("출력 폴더: %s" % out_dir)
        return

    # ---------------- 수동 실행용: 한 파일 + zip ----------------
    meta["generated_utc"] = utc_now().strftime("%Y-%m-%dT%H:%MZ")
    result = {"meta": meta, "storms": storms}
    tag = "%d_%s" % (year, basin.lower())
    json_path = os.path.join(out_dir, "typhoon_%s.json" % tag)
    dump_json(json_path, result)
    summary_path = os.path.join(out_dir, "summary.txt")
    techs = write_summary(summary_path, storms, skipped_all, year, basin, sources)

    zip_path = os.path.join(out_dir, "typhoon_%s_bundle.zip" % tag)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(json_path, os.path.basename(json_path))
        z.write(summary_path, "summary.txt")
        for fn in sorted(os.listdir(raw_dir)):
            low = fn.lower()
            if not low.endswith(".dat"):
                continue
            if low.startswith("b") or (args.zip_raw and low.startswith("a")):
                z.write(os.path.join(raw_dir, fn), "raw/" + fn)

    say("")
    say("=== 완료 ===")
    say("태풍 %d개, 모델/기관 %d종" % (len(storms), len(techs)))
    say("JSON : %s  (%.1f MB)" % (json_path, os.path.getsize(json_path) / 1e6))
    say("요약 : %s" % summary_path)
    say("")
    say(">>> 이 파일을 Claude 대화에 첨부해 주세요:")
    say("    %s  (%.1f MB)" % (zip_path, os.path.getsize(zip_path) / 1e6))


if __name__ == "__main__":
    main()
