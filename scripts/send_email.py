import html
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LATEST_PATH = ROOT / "public" / "data" / "latest.json"
SITE_URL = "https://ozablon61-cpu.github.io/nyalenda-edition/"


def main() -> None:
    user = os.environ.get("GMAIL_USER", "").strip()
    app_pw = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    to_addr = os.environ.get("NOTIFY_EMAIL", "").strip() or user

    if not user or not app_pw:
        print("[SKIP] GMAIL_USER or GMAIL_APP_PASSWORD not set — skipping email.")
        return

    if not LATEST_PATH.exists():
        print("[SKIP] latest.json not found.")
        return

    data = json.loads(LATEST_PATH.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    lead = data.get("lead", {})
    desks = data.get("desks") or {}

    desk_rows = []
    if desks:
        for d in desks.values():
            feats = d.get("featured") or []
            if not feats:
                continue
            top = feats[0]
            wire_n = len(d.get("wire") or [])
            desk_rows.append((d.get("label", ""), top.get("headline", ""), top.get("source_name", ""), wire_n))
    else:
        for key, label in (("kenya_local", "Kisumu & Kenya"), ("africa_world", "Africa & World"), ("medicine", "Medicine")):
            items = data.get(key) or []
            if items:
                desk_rows.append((label, items[0].get("headline", ""), items[0].get("source_name", ""), len(items)))

    stats = (
        f"{meta.get('total_features', len(desk_rows))} full stories · "
        f"{meta.get('total_wire', 0)} wire dispatches · "
        f"{meta.get('desk_count', len(desk_rows))} desks"
    )
    subject = f"The Nyalenda Edition — {meta.get('day_label', meta.get('date', 'Tonight'))}"

    plain = [
        f"THE NYALENDA EDITION — Issue No. {meta.get('issue_number', '')}",
        f"{meta.get('day_label', '')} | {meta.get('generated_at_eat', '')}",
        stats,
        "",
        f"LEAD: {lead.get('headline', meta.get('front_headline', ''))}",
        f"{lead.get('subhead') or lead.get('summary', '')}",
        "",
    ]
    for label, hl, src, wn in desk_rows:
        plain.append(f"{label.upper()} (+{wn} wire): {hl} [{src}]")
    plain.extend(["", f"Open tonight's complete edition: {SITE_URL}"])

    rows_html = "".join(
        f"<tr><td style='padding:7px 8px;border-bottom:1px solid #d5ccbc;vertical-align:top;'>"
        f"<div style='font-family:Arial,sans-serif;font-size:10px;font-weight:700;letter-spacing:0.8px;text-transform:uppercase;color:#b3261e;'>{html.escape(label)} <span style='color:#6b6258;'>· +{wn} wire</span></div>"
        f"<div style='font-weight:700;margin-top:2px;font-size:14px;'>{html.escape(hl)}</div>"
        f"</td></tr>"
        for label, hl, _src, wn in desk_rows
    )

    html_body = f"""<!doctype html>
<html><body style="margin:0;padding:16px;background:#e7e1d5;font-family:Georgia,serif;color:#1a1816;">
  <div style="max-width:620px;margin:0 auto;background:#faf6ee;border:1px solid #d5ccbc;padding:22px 24px;">
    <div style="text-align:center;border-bottom:3px double #231f1a;padding-bottom:10px;margin-bottom:14px;">
      <div style="font-family:Arial,sans-serif;font-size:10px;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:#b3261e;">Complete Evening Broadsheet</div>
      <h1 style="margin:4px 0;font-size:28px;">The Nyalenda Edition</h1>
      <div style="font-family:Arial,sans-serif;font-size:11px;color:#5a534a;">Issue No. {html.escape(str(meta.get('issue_number', '')))} · {html.escape(meta.get('day_label', ''))} · {html.escape(stats)}</div>
    </div>
    <h2 style="margin:0 0 6px;font-size:20px;line-height:1.25;">{html.escape(lead.get('headline', meta.get('front_headline', '')))}</h2>
    <p style="margin:0 0 14px;color:#3d3732;line-height:1.5;">{html.escape(lead.get('subhead') or lead.get('summary', ''))}</p>
    <table style="width:100%;border-collapse:collapse;border-top:2px solid #231f1a;">{rows_html}</table>
    <div style="text-align:center;margin:22px 0 8px;">
      <a href="{SITE_URL}" style="display:inline-block;background:#1a1816;color:#faf6ee;text-decoration:none;font-family:Arial,sans-serif;font-weight:700;font-size:13px;padding:11px 24px;border-radius:4px;">Open Tonight's Complete Edition →</a>
    </div>
    <p style="font-family:Arial,sans-serif;font-size:11px;color:#5a534a;text-align:center;margin:12px 0 0;">Archive stores up to 5 days back · KSh 0 · Zero doomscrolling.</p>
  </div>
</body></html>"""

    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content("\n".join(plain))
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as smtp:
        smtp.login(user, app_pw)
        smtp.send_message(msg)
    print(f"[DONE] Sent evening edition email to {to_addr}.")


if __name__ == "__main__":
    main()