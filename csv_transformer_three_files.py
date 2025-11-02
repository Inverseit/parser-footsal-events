import os
import csv
from typing import List, Tuple, Optional, Dict, Any

from bs4 import BeautifulSoup


PROJECT_ROOT = os.path.dirname(__file__)

# Target files (only these three)
TARGET_FILES = [
    os.path.join(
        PROJECT_ROOT,
        "outputs",
        "championship",
        "2022",
        "ODESUR_Games_-_Men_-_Paraguay_2022",
        "Round.html",
    ),
    os.path.join(
        PROJECT_ROOT,
        "outputs",
        "championship",
        "2018",
        "Visegrad_Cup_-_A_-_Nymburk_2018",
        "Round.html",
    ),
    os.path.join(
        PROJECT_ROOT,
        "outputs",
        "championship",
        "2019",
        "CAF_Futsal_Cup_of_Nations_-_Qualifiers_2019",
        "Round.html",
    ),
]


OUTPUT_CSV = os.path.join(PROJECT_ROOT, "matches_to_append.csv")


def read_text(elem) -> str:
    if elem is None:
        return ""
    text = elem.get_text("\n", strip=True)
    # Collapse internal multiple spaces within a single text node
    return " ".join(text.split())


def parse_components_from_path(html_path: str) -> Tuple[str, str, str]:
    # Expecting: .../outputs/championship/{year}/{tournament}/{stage}.html
    parts = os.path.normpath(html_path).split(os.sep)
    try:
        idx = parts.index("championship")
    except ValueError:
        raise ValueError("Path does not include 'championship' root")
    # After 'championship': year, tournament, file
    if len(parts) < idx + 3 + 1:
        raise ValueError("Path does not conform to expected structure")
    year = parts[idx + 1]
    tournament_name = parts[idx + 2]
    stage_file = os.path.splitext(parts[idx + 3])[0]
    return year, tournament_name, stage_file


def is_group_title_row(tr) -> bool:
    # Group title rows have a single td with colspan covering all columns
    tds = tr.find_all("td")
    if len(tds) != 1:
        return False
    colspan = tds[0].get("colspan")
    if not colspan:
        return False
    # Title text usually like 'Round 1' (sometimes with extra spaces)
    title = read_text(tds[0]).lower()
    return "round" in title


def is_header_row(tr) -> bool:
    # Date/Time | Match header
    tds = tr.find_all("td")
    if len(tds) < 2:
        return False
    return read_text(tds[0]) == "Date/Time" and "Match" in read_text(tds[1])


def parse_results_with_groups(table) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    current_group_title: Optional[str] = None

    for tr in table.find_all("tr"):
        if is_group_title_row(tr):
            title_text = read_text(tr.find("td"))
            # Normalize multiple spaces, e.g., 'Round  1' -> 'Round 1'
            current_group_title = " ".join(title_text.split())
            continue

        if is_header_row(tr):
            # Skip column header row present before each group of matches
            continue

        tds = tr.find_all("td")
        if len(tds) < 5:
            # Non-data row; skip
            continue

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
                # Note: we set section_title to the current group title (e.g., 'Round 1')
                "section_title": current_group_title or "Round",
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

    return rows


def find_results_tables(soup: BeautifulSoup) -> List[Any]:  # type: ignore[name-defined]
    container = soup.find(id="ctl00_ContentPlaceHolder1_pnlGare") or soup
    tables = container.find_all("table")
    results_tables = []
    for tbl in tables:
        tid = (tbl.get("id") or "").strip()
        if tid.startswith("ctl00_ContentPlaceHolder1_tbr_"):
            results_tables.append(tbl)
    # Fallback: if no id match, try second table (after standings) if present
    if not results_tables and len(tables) >= 2:
        results_tables.append(tables[-1])
    return results_tables


def process_one_file(html_path: str) -> Tuple[List[Dict[str, Any]], Optional[str], Dict[str, str]]:
    meta: Dict[str, str] = {}
    try:
        year, tournament_name, stage_file = parse_components_from_path(html_path)
        meta = {
            "year": year,
            "tournament_name": tournament_name,
            "stage_file": stage_file,
            "source_path": os.path.abspath(html_path),
        }
    except Exception as e:
        return [], f"Path parse error: {e}", {}

    try:
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
    except Exception as e:
        return [], f"Failed to read file: {e}", meta

    soup = BeautifulSoup(html, "html.parser")
    results_tables = find_results_tables(soup)
    if not results_tables:
        return [], "No results table found", meta

    matches: List[Dict[str, Any]] = []
    for table in results_tables:
        rows = parse_results_with_groups(table)
        matches.extend(rows)

    # Enrich with meta
    for r in matches:
        r.update(meta)

    return matches, None, meta


def write_output(rows: List[Dict[str, Any]]) -> None:
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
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
        for r in rows:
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


def run() -> None:
    all_rows: List[Dict[str, Any]] = []
    for path in TARGET_FILES:
        if not os.path.isfile(path):
            # Skip silently; this script is purpose-built for known files
            continue
        rows, err, _meta = process_one_file(path)
        if err:
            # Do not write skipped list here; user will handle manually
            continue
        all_rows.extend(rows)

    write_output(all_rows)


if __name__ == "__main__":
    run()


