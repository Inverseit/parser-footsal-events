import os
import csv
from typing import List, Tuple, Optional, Dict, Any

from bs4 import BeautifulSoup


PROJECT_ROOT = os.path.dirname(__file__)
INPUT_ROOT = os.path.join(PROJECT_ROOT, "outputs", "championship")

MATCHES_CSV = os.path.join(PROJECT_ROOT, "matches.csv")
STANDINGS_CSV = os.path.join(PROJECT_ROOT, "standings.csv")
SKIPPED_CSV = os.path.join(PROJECT_ROOT, "skipped_files.csv")


def read_text(elem) -> str:
    if elem is None:
        return ""
    text = elem.get_text("\n", strip=True)
    return text


def extract_title_from_table(table) -> Optional[str]:
    first_tr = table.find("tr")
    if not first_tr:
        return None
    first_td = first_tr.find("td")
    if not first_td:
        return None
    # Titles are typically in a span
    span = first_td.find("span")
    if span:
        title = read_text(span)
        return title or None
    return read_text(first_td) or None


def is_standings_table(table) -> bool:
    table_id = table.get("id", "")
    if table_id.startswith("ctl00_ContentPlaceHolder1_tbs_"):
        return True
    if table_id.startswith("ctl00_ContentPlaceHolder1_tbr_"):
        return False
    # Fallback by header detection
    trs = table.find_all("tr")
    if len(trs) < 2:
        return False
    header_tds = trs[1].find_all("td")
    headers = [read_text(td) for td in header_tds]
    expected = ["#", "Team", "PT", "MP", "W", "D", "L", "GF", "GA", "+/-"]
    return headers == expected


def is_results_table(table) -> bool:
    table_id = table.get("id", "")
    if table_id.startswith("ctl00_ContentPlaceHolder1_tbr_"):
        return True
    if table_id.startswith("ctl00_ContentPlaceHolder1_tbs_"):
        return False
    # Fallback by header detection
    trs = table.find_all("tr")
    if len(trs) < 2:
        return False
    header_tds = trs[1].find_all("td")
    headers = [read_text(td) for td in header_tds]
    # Expect first header cell to be Date/Time and a second group labelled Match
    return len(headers) >= 2 and headers[0] == "Date/Time" and "Match" in headers[1]


def parse_standings_table(table, section_title: Optional[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    trs = table.find_all("tr")
    # Empty standings tables (e.g., for Finals) are acceptable
    if not trs:
        return [], None
    # Some empty tables may contain only a title row
    if len(trs) == 1:
        return [], None

    header_tds = trs[1].find_all("td")
    headers = [read_text(td) for td in header_tds]
    expected = ["#", "Team", "PT", "MP", "W", "D", "L", "GF", "GA", "+/-"]
    if headers != expected:
        return [], f"Unexpected standings header: {headers}"

    rows: List[Dict[str, Any]] = []
    for tr in trs[2:]:
        tds = tr.find_all("td")
        # Skip non-data rows
        if len(tds) < 10:
            # If there are any non-data rows interleaved, treat as structural issue
            return [], "Standings row has fewer than 10 cells"
        values = [read_text(td) for td in tds[:10]]
        rank, team, pt, mp, w, d, l, gf, ga, gd = values
        # Basic numeric validation
        try:
            int(rank)
            int(pt)
            int(mp)
            int(w)
            int(d)
            int(l)
            int(gf)
            int(ga)
            int(gd) if gd.replace("-", "").isdigit() else int(gd)  # allow negative
        except Exception:
            return [], "Non-numeric value in standings row"

        rows.append(
            {
                "section_title": section_title or "",
                "rank": rank,
                "team": team,
                "points": pt,
                "matches_played": mp,
                "wins": w,
                "draws": d,
                "losses": l,
                "goals_for": gf,
                "goals_against": ga,
                "goal_diff": gd,
            }
        )

    return rows, None


def parse_results_table(table, section_title: Optional[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    trs = table.find_all("tr")
    if len(trs) < 2:
        return [], "Results table missing expected header rows"

    rows: List[Dict[str, Any]] = []
    # Data rows start after the two header rows
    for tr in trs[2:]:
        tds = tr.find_all("td")
        if len(tds) < 5:
            return [], "Match row has fewer than 5 core cells"

        date_text = read_text(tds[0])
        team1 = read_text(tds[1])
        team2 = read_text(tds[2])
        score1_text = read_text(tds[3])
        score2_text = read_text(tds[4])

        row_broken = False
        try:
            score1_val = int(score1_text)
            score1_str = str(score1_val)
        except Exception:
            score1_str = "null"
            row_broken = True

        try:
            score2_val = int(score2_text)
            score2_str = str(score2_val)
        except Exception:
            score2_str = "null"
            row_broken = True

        # Tooltip (optional) usually in the last cell
        tooltip_raw = None
        if len(tds) >= 6:
            tip = tds[5].select_one(".tooltip .tooltiptext") or tds[5].find(class_="tooltiptext")
            if tip is not None:
                tooltip_raw = read_text(tip) or None

        if row_broken:
            winner = "null"
        else:
            s1 = int(score1_str)
            s2 = int(score2_str)
            if s1 > s2:
                winner = "Team1"
            elif s1 < s2:
                winner = "Team2"
            else:
                winner = "Draw"

        rows.append(
            {
                "section_title": section_title or "",
                "date": date_text,
                "team1": team1,
                "team2": team2,
                "score1": score1_str,
                "score2": score2_str,
                "winner": winner,
                "tooltip_raw": tooltip_raw,
                "row_broken": "true" if row_broken else "false",
            }
        )

    return rows, None


def parse_components_from_path(html_path: str) -> Tuple[str, str, str]:
    rel = os.path.relpath(html_path, INPUT_ROOT)
    parts = rel.split(os.sep)
    if len(parts) < 3:
        raise ValueError("Path does not conform to expected structure")
    year = parts[0]
    tournament_name = parts[1]
    stage_file = os.path.splitext(parts[-1])[0]
    return year, tournament_name, stage_file


def process_file(html_path: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    try:
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
    except Exception as e:
        return [], [], f"Failed to read file: {e}"

    soup = BeautifulSoup(html, "html.parser")
    container = soup.find(id="ctl00_ContentPlaceHolder1_pnlGare") or soup
    tables = container.find_all("table")

    all_matches: List[Dict[str, Any]] = []
    all_standings: List[Dict[str, Any]] = []
    errors: List[str] = []

    # If there are no tables at all, it's a structural error
    if not tables:
        return [], [], "No tables found in content"

    for table in tables:
        section_title = extract_title_from_table(table)

        if is_standings_table(table):
            rows, err = parse_standings_table(table, section_title)
            if err:
                errors.append(err)
                continue
            all_standings.extend(rows)
            continue

        if is_results_table(table):
            rows, err = parse_results_table(table, section_title)
            if err:
                errors.append(err)
                continue
            all_matches.extend(rows)
            continue

        # Neither standings nor results — ignore silently

    # If any errors occurred while parsing this file, flag and drop its data
    if errors:
        reason = "; ".join(sorted(set(errors)))
        return [], [], reason

    return all_matches, all_standings, None


def write_csvs(matches_rows: List[Dict[str, Any]], standings_rows: List[Dict[str, Any]], skipped_rows: List[Dict[str, Any]]) -> None:
    # Matches CSV
    with open(MATCHES_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "year",
            "tournament_name",
            "stage_file",
            "section_title",
            "date",
            "team1",
            "team2",
            "score1",
            "score2",
            "winner",
            "tooltip_raw",
            "row_broken",
            "source_path",
        ])
        for r in matches_rows:
            writer.writerow([
                r.get("year", ""),
                r.get("tournament_name", ""),
                r.get("stage_file", ""),
                r.get("section_title", ""),
                r.get("date", ""),
                r.get("team1", ""),
                r.get("team2", ""),
                r.get("score1", ""),
                r.get("score2", ""),
                r.get("winner", ""),
                r.get("tooltip_raw", None),
                r.get("row_broken", "false"),
                r.get("source_path", ""),
            ])

    # Standings CSV
    with open(STANDINGS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "year",
            "tournament_name",
            "stage_file",
            "section_title",
            "rank",
            "team",
            "points",
            "matches_played",
            "wins",
            "draws",
            "losses",
            "goals_for",
            "goals_against",
            "goal_diff",
            "source_path",
        ])
        for r in standings_rows:
            writer.writerow([
                r.get("year", ""),
                r.get("tournament_name", ""),
                r.get("stage_file", ""),
                r.get("section_title", ""),
                r.get("rank", ""),
                r.get("team", ""),
                r.get("points", ""),
                r.get("matches_played", ""),
                r.get("wins", ""),
                r.get("draws", ""),
                r.get("losses", ""),
                r.get("goals_for", ""),
                r.get("goals_against", ""),
                r.get("goal_diff", ""),
                r.get("source_path", ""),
            ])

    # Skipped CSV
    with open(SKIPPED_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "year",
            "tournament_name",
            "stage_file",
            "section_title",
            "reason",
            "source_path",
        ])
        for r in skipped_rows:
            writer.writerow([
                r.get("year", ""),
                r.get("tournament_name", ""),
                r.get("stage_file", ""),
                r.get("section_title", None),
                r.get("reason", ""),
                r.get("source_path", ""),
            ])


def run() -> None:
    matches_rows: List[Dict[str, Any]] = []
    standings_rows: List[Dict[str, Any]] = []
    skipped_rows: List[Dict[str, Any]] = []

    for root, _, files in os.walk(INPUT_ROOT):
        for fname in files:
            if not fname.lower().endswith(".html"):
                continue
            html_path = os.path.join(root, fname)
            abs_path = os.path.abspath(html_path)

            try:
                year, tournament_name, stage_file = parse_components_from_path(html_path)
            except Exception as e:
                skipped_rows.append(
                    {
                        "year": "",
                        "tournament_name": "",
                        "stage_file": os.path.splitext(fname)[0],
                        "section_title": None,
                        "reason": f"Path parse error: {e}",
                        "source_path": abs_path,
                    }
                )
                continue

            file_matches, file_standings, err = process_file(html_path)
            if err:
                skipped_rows.append(
                    {
                        "year": year,
                        "tournament_name": tournament_name,
                        "stage_file": stage_file,
                        "section_title": None,
                        "reason": err,
                        "source_path": abs_path,
                    }
                )
                continue

            for r in file_matches:
                r.update(
                    {
                        "year": year,
                        "tournament_name": tournament_name,
                        "stage_file": stage_file,
                        "source_path": abs_path,
                    }
                )
                matches_rows.append(r)

            for r in file_standings:
                r.update(
                    {
                        "year": year,
                        "tournament_name": tournament_name,
                        "stage_file": stage_file,
                        "source_path": abs_path,
                    }
                )
                standings_rows.append(r)

    write_csvs(matches_rows, standings_rows, skipped_rows)


if __name__ == "__main__":
    run()


