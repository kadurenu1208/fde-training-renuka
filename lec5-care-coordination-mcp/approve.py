"""Human approval step for prepared bookings and referrals (BR-01: a person approves every write).

Run by the coordinator in their own terminal, never by the model:

    CCA_USER=coord.alice uv run python approve.py list
    CCA_USER=coord.alice uv run python approve.py approve wrq_0123456789ab
    CCA_USER=coord.alice uv run python approve.py reject  wrq_0123456789ab --reason "wrong clinic"

`approve` shows the exact request, asks for confirmation, signs a single-use approval bound to those
parameters and hands it to the write service, which books or refers as the approver.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from cca.approvals import ApprovalError, ApprovalSigner, RequestStore
from cca.identity import Panels
from cca.settings import Settings
from cca.write_service import WriteService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show requests waiting for approval")
    ap = sub.add_parser("approve", help="approve and execute a request")
    ap.add_argument("request_id")
    ap.add_argument("--yes", action="store_true", help="skip the interactive confirmation (scripts and tests)")
    rj = sub.add_parser("reject", help="reject a request")
    rj.add_argument("request_id")
    rj.add_argument("--reason", required=True)
    args = parser.parse_args()

    settings = Settings.from_env()
    approver = settings.user
    store = RequestStore(settings)

    if args.cmd == "list":
        pending = store.list("pending_approval")
        if not pending:
            print("No requests waiting for approval.")
        for r in pending:
            print(f"{r['request_id']}  [{r['kind']}]  prepared by {r['prepared_by']}\n    {r['summary']}")
        return 0

    request = store.get(args.request_id)
    if request is None:
        print(f"Unknown request {args.request_id}", file=sys.stderr)
        return 1
    if request["status"] != "pending_approval":
        print(f"Request is {request['status']}; nothing to do.", file=sys.stderr)
        return 1
    try:
        Panels(settings).require(approver, request["params"]["patient_id"])
    except Exception as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1

    if args.cmd == "reject":
        store.update(args.request_id, status="rejected", rejected_by=approver, rejection_reason=args.reason)
        print(f"Rejected {args.request_id}.")
        return 0

    print(f"Request {request['request_id']} ({request['kind']}), prepared by {request['prepared_by']}:")
    print(json.dumps(request["params"], indent=2))
    if not args.yes and input(f"Approve and execute as {approver}? Type 'yes': ").strip().lower() != "yes":
        print("Not approved.")
        return 1

    store.update(args.request_id, status="approved", approver=approver)
    token = ApprovalSigner(settings).issue(store.get(args.request_id), approver)
    try:
        result = asyncio.run(WriteService(settings).execute(args.request_id, token))
    except ApprovalError as exc:
        print(f"Refused by write service: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Write failed: {exc}. The request is marked failed; prepare a new one.", file=sys.stderr)
        return 1
    print(f"Done: {json.dumps(result)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
