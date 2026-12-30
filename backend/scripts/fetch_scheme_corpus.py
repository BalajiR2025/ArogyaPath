"""Politely fetch public official scheme pages/PDFs respecting robots.txt into corpus/."""

from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from pypdf import PdfReader
import yaml

CORPUS_DIR = Path(__file__).resolve().parents[1] / "app" / "schemes" / "corpus"
USER_AGENT = "ArogyaPathResearch/0.1 (+https://github.com/BalajiR2025/ArogyaPath; non-commercial research)"

TARGETS: list[dict[str, str]] = [
    {
        "filename": "cmchis_official_overview.txt",
        "scheme_code": "cmchis",
        "scheme_name": "Chief Minister's Comprehensive Health Insurance Scheme (CMCHIS)",
        "scheme_level": "state",
        "language": "en",
        "doc_title": "CMCHIS Official Portal Overview & Benefits",
        "url": "https://www.cmchistn.com/",
    },
    {
        "filename": "cmchis_official_salient_features.txt",
        "scheme_code": "cmchis",
        "scheme_name": "Chief Minister's Comprehensive Health Insurance Scheme (CMCHIS)",
        "scheme_level": "state",
        "language": "en",
        "doc_title": "CMCHIS Salient Features & Eligibility",
        "url": "https://www.cmchistn.com/eligibility.php",
    },
    {
        "filename": "pmjay_nha_official.txt",
        "scheme_code": "pmjay",
        "scheme_name": "Ayushman Bharat Pradhan Mantri Jan Arogya Yojana (AB-PMJAY)",
        "scheme_level": "central",
        "language": "en",
        "doc_title": "NHA Official AB-PMJAY Overview & Entitlements",
        "url": "https://nha.gov.in/PM-JAY",
    },
    {
        "filename": "pmjay_portal_about.txt",
        "scheme_code": "pmjay",
        "scheme_name": "Ayushman Bharat Pradhan Mantri Jan Arogya Yojana (AB-PMJAY)",
        "scheme_level": "central",
        "language": "en",
        "doc_title": "AB-PMJAY Official About & Coverage",
        "url": "https://pmjay.gov.in/about/pmjay",
    },
    {
        "filename": "mrmbs_tn_official.txt",
        "scheme_code": "mrmbs",
        "scheme_name": "Dr. Muthulakshmi Reddy Maternity Benefit Scheme (MRMBS)",
        "scheme_level": "state",
        "language": "en",
        "doc_title": "Tamil Nadu Government MRMBS Maternity Benefit Scheme",
        "url": "https://www.tn.gov.in/scheme/data_view/19684",
    },
    {
        "filename": "esic_medical_benefit.txt",
        "scheme_code": "esic",
        "scheme_name": "ESIC Medical Benefit",
        "scheme_level": "central",
        "language": "en",
        "doc_title": "Employees State Insurance Corporation (ESIC) Medical Benefits",
        "url": "https://www.esic.gov.in/medical-benefits",
    },
    {
        "filename": "irdai_arogya_sanjeevani_guide.txt",
        "scheme_code": "arogya_sanjeevani",
        "scheme_name": "Arogya Sanjeevani Standard Health Insurance Policy (IRDAI)",
        "scheme_level": "private_insurer",
        "language": "en",
        "doc_title": "IRDAI Policyholder Health Insurance Guide",
        "url": "https://policyholder.gov.in/health-insurance",
    },
]


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip += 1
        elif tag in {"p", "h1", "h2", "h3", "h4", "li", "tr", "div", "section"}:
            self.chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            cleaned = re.sub(r"\s+", " ", data).strip()
            if cleaned:
                self.chunks.append(cleaned + " ")


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    raw = "".join(parser.chunks)
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines()]
    lines = [line for line in lines if len(line) >= 3]
    return "\n".join(lines)


def _check_robots(client: httpx.Client, url: str) -> tuple[bool, str]:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = client.get(robots_url, timeout=8.0)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            allowed = rp.can_fetch(USER_AGENT, url)
            return allowed, "robots.txt checked"
        return True, f"robots.txt HTTP {resp.status_code}"
    except Exception as exc:
        return True, f"robots.txt unavailable ({exc})"


def main() -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    report: dict[str, Any] = {"fetched_at": now_iso, "fetched": [], "blocked_or_failed": []}
    manifest_docs: list[dict[str, Any]] = []

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf,*/*;q=0.8"}
    with httpx.Client(headers=headers, follow_redirects=True, timeout=15.0) as client:
        for item in TARGETS:
            url = item["url"]
            allowed, robots_note = _check_robots(client, url)
            if not allowed:
                report["blocked_or_failed"].append(
                    {
                        "filename": item["filename"],
                        "url": url,
                        "reason": f"Disallowed by robots.txt ({robots_note})",
                    }
                )
                continue

            time.sleep(0.8)
            try:
                resp = client.get(url)
                if resp.status_code >= 400:
                    report["blocked_or_failed"].append(
                        {
                            "filename": item["filename"],
                            "url": url,
                            "reason": f"HTTP {resp.status_code}",
                        }
                    )
                    continue

                ctype = (resp.headers.get("content-type") or "").lower()
                dest = CORPUS_DIR / item["filename"]
                if "pdf" in ctype or url.lower().endswith(".pdf"):
                    pdf_path = CORPUS_DIR / (Path(item["filename"]).stem + ".pdf")
                    pdf_path.write_bytes(resp.content)
                    reader = PdfReader(str(pdf_path))
                    text = "\n\n".join((p.extract_text() or "").strip() for p in reader.pages)
                    dest.write_text(text, encoding="utf-8")
                else:
                    text = _html_to_text(resp.text)
                    if len(text) < 120:
                        report["blocked_or_failed"].append(
                            {
                                "filename": item["filename"],
                                "url": url,
                                "reason": f"Extracted text too short ({len(text)} chars; likely JS-rendered or blocked)",
                            }
                        )
                        continue
                    header = f"# {item['doc_title']}\nSource: {url}\nRetrieved: {now_iso}\n\n"
                    dest.write_text(header + text, encoding="utf-8")

                manifest_docs.append(
                    {
                        "filename": item["filename"],
                        "scheme_code": item["scheme_code"],
                        "scheme_name": item["scheme_name"],
                        "scheme_level": item["scheme_level"],
                        "language": item["language"],
                        "doc_title": item["doc_title"],
                        "source_url": url,
                        "last_verified": now_iso,
                    }
                )
                report["fetched"].append(
                    {
                        "filename": item["filename"],
                        "url": url,
                        "chars": dest.stat().st_size,
                        "robots": robots_note,
                    }
                )
            except Exception as exc:
                report["blocked_or_failed"].append(
                    {"filename": item["filename"], "url": url, "reason": str(exc)}
                )

    manifest_path = CORPUS_DIR / "manifest.yaml"
    manifest_path.write_text(
        yaml.safe_dump({"documents": manifest_docs}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    report_path = CORPUS_DIR / "fetch_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
