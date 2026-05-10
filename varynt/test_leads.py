"""
Run from varynt/: python test_leads.py
Requires server running: python app/main.py
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

BASE = "http://localhost:8000"
API_KEY = "6332ab7686c4f583a2dc5dd40a0cde5bb047b78daa5b5bd8faa368b5c6c71a01"
REPORT = Path(__file__).parent / "test_report.json"

TESTS = [
    {
        "id": "T01", "name": "Health check",
        "method": "GET", "url": f"{BASE}/health",
        "expect_status": 200,
    },
    {
        "id": "T02", "name": "HOT lead — public",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {
            "name": "Sarah Chen", "email": "sarah.hot@techcorp.io",
            "phone": "+1-555-0101", "company": "TechCorp",
            "message": "We're ready to start immediately. Need a proposal for a full digital marketing overhaul. What's your pricing?",
            "budget": "$50k", "timeline": "ASAP", "source": "website_form",
        },
        "expect_status": 200, "expect_tier": "hot",
    },
    {
        "id": "T03", "name": "WARM lead — public",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {
            "name": "Marcus Rivera", "email": "marcus.warm@startup.co",
            "company": "StartupCo",
            "message": "I'm interested in your SEO services. We're evaluating a few agencies right now.",
            "budget": "$5k", "timeline": "3 months", "source": "chat_widget",
        },
        "expect_status": 200, "expect_tier": "warm",
    },
    {
        "id": "T04", "name": "COLD lead — public",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {
            "name": "Jamie Lee", "email": "jamie.cold@personal.com",
            "message": "Just curious about what you do. Maybe someday I'll need help.",
            "source": "website_form",
        },
        "expect_status": 200, "expect_tier": "cold",
    },
    {
        "id": "T05", "name": "Authenticated — valid key",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify",
        "headers": {"X-API-Key": API_KEY},
        "body": {
            "name": "Priya Sharma", "email": "priya.auth@enterprise.com",
            "company": "Enterprise Ltd",
            "message": "We need to hire an agency for a large-scale campaign. Ready to sign a contract.",
            "budget": "$100k", "timeline": "immediately", "source": "api",
        },
        "expect_status": 200, "expect_tier": "hot",
    },
    {
        "id": "T06", "name": "Authenticated — missing key",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify",
        "body": {"name": "Test", "email": "test@test.com", "message": "no key", "source": "api"},
        "expect_status": 422,
    },
    {
        "id": "T07", "name": "Authenticated — wrong key",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify",
        "headers": {"X-API-Key": "bad-key"},
        "body": {"name": "Test", "email": "test@test.com", "message": "wrong key", "source": "api"},
        "expect_status": 401,
    },
    {
        "id": "T08", "name": "Validation — invalid email",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {"name": "Bad", "email": "not-an-email", "message": "test", "source": "website_form"},
        "expect_status": 422,
    },
    {
        "id": "T09", "name": "Validation — missing fields",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {"name": "No Email"},
        "expect_status": 422,
    },
    {
        "id": "T10", "name": "Dedup — same email within 5 min",
        "method": "POST", "url": f"{BASE}/api/v1/leads/qualify/public",
        "body": {
            "name": "Sarah Chen", "email": "sarah.hot@techcorp.io",
            "message": "Submitting again", "source": "website_form",
        },
        "expect_status": 429,
    },
    # --- Vector search ---
    {
        "id": "T11", "name": "Vector search — semantic query",
        "method": "POST", "url": f"{BASE}/api/v1/search/leads",
        "headers": {"X-API-Key": API_KEY},
        "body": {"query": "digital marketing agency proposal pricing", "n_results": 3},
        "expect_status": 200,
    },
    {
        "id": "T12", "name": "Vector search — tier filter (hot only)",
        "method": "POST", "url": f"{BASE}/api/v1/search/leads",
        "headers": {"X-API-Key": API_KEY},
        "body": {"query": "ready to start campaign", "n_results": 5, "tier_filter": "hot"},
        "expect_status": 200,
    },
    {
        "id": "T13", "name": "Vector search — stats",
        "method": "GET", "url": f"{BASE}/api/v1/search/stats",
        "headers": {"X-API-Key": API_KEY},
        "expect_status": 200,
    },
    {
        "id": "T14", "name": "Vector search — no auth",
        "method": "POST", "url": f"{BASE}/api/v1/search/leads",
        "body": {"query": "test", "n_results": 3},
        "expect_status": 422,
    },
]


def run_test(test: dict, client: httpx.Client) -> dict:
    t0 = time.perf_counter()
    headers = {"Content-Type": "application/json", **test.get("headers", {})}
    try:
        if test["method"] == "GET":
            resp = client.get(test["url"], headers=headers)
        else:
            resp = client.post(test["url"], headers=headers, json=test.get("body"))

        elapsed = round((time.perf_counter() - t0) * 1000, 1)
        data = resp.json()
        passed = resp.status_code == test["expect_status"]

        tier_ok = None
        if "expect_tier" in test and resp.status_code == 200:
            tier_ok = data.get("classification", {}).get("tier") == test["expect_tier"]
            passed = passed and tier_ok

        return {
            **{k: test[k] for k in ("id", "name", "method", "url", "expect_status")},
            "status": "PASS" if passed else "FAIL",
            "actual_status": resp.status_code,
            "elapsed_ms": elapsed,
            "tier_check": tier_ok,
            "response": data,
        }
    except Exception as exc:
        return {**{k: test[k] for k in ("id", "name")}, "status": "ERROR", "error": str(exc)}


def main() -> int:
    for _ in range(10):
        try:
            httpx.get(f"{BASE}/health", timeout=2)
            break
        except Exception:
            time.sleep(1)
    else:
        print(f"Server not reachable at {BASE}. Run: python app/main.py")
        return 1

    results = []
    with httpx.Client(timeout=30) as client:
        for test in TESTS:
            r = run_test(test, client)
            results.append(r)
            icon = "✓" if r["status"] == "PASS" else "✗"
            print(f"  {icon} [{r['id']}] {r['name']} — {r['status']} ({r.get('actual_status', '?')} / {r.get('elapsed_ms', '?')}ms)")

    passed = sum(1 for r in results if r["status"] == "PASS")
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "pass_rate": f"{round(passed / len(results) * 100)}%",
        },
        "results": results,
    }

    REPORT.write_text(json.dumps(report, indent=2))
    print(f"\n{passed}/{len(results)} passed — report saved to {REPORT.name}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
