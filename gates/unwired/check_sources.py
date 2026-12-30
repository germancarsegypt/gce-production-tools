#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة المصادر — تتنادى من gate_all زي أي بوابة: <ep> [video].

كل ادعاء في السكربت لازم له سند في sources.txt أو صف في numbers.csv بمصدره.
أي ادعاء من غير سند = FAIL، والفيديو مبيخرجش.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit_sources import audit  # noqa: E402


def main():
    ep = sys.argv[1].rstrip("/")
    r = audit(ep)
    if r["verdict"] == "NO-SCRIPT":
        print("-- FAIL: مفيش script.txt"); sys.exit(1)
    if r["verdict"] == "NO-SOURCES":
        print("-- FAIL: مفيش sources.txt — مفيش سند لأي ادعاء"); sys.exit(1)
    for c in r["claims"]:
        print("   سطر %d [%s: %s] «%s»" % (c["line"], c["kind"], c["token"], c["text"]))
    print("-- %s · %d ادعاء من غير مصدر من %d سطر"
          % (r["verdict"], len(r["claims"]), r["lines"]))
    sys.exit(0 if r["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
