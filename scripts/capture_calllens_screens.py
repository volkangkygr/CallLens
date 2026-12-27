#!/usr/bin/env python3
"""CallLens UI screenshots (1440×900 @2x) and CallLens_Screens.pdf.

Usage (repo root, backend/venv with playwright):

  backend/venv/bin/python scripts/capture_calllens_screens.py

Env:
  CALLENS_BASE_URL     default http://127.0.0.1:5173
  CALLENS_API_BASE_URL default http://127.0.0.1:8000
  CALLENS_CALL_ID      optional; longest completed call if unset
  CALLENS_REVIEWER_UID optional; default sirket-a reviewer UID
  CALLENS_SCREENSHOT_DIR  output folder (default docs/screenshots)
  CALLENS_PDF_NAME     PDF filename inside output dir (default CallLens_Screens.pdf)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from io import BytesIO
from pathlib import Path

from firebase_admin import auth
from PIL import Image
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
FRONTEND_ENV = ROOT / "frontend" / ".env.local"
_SCREENSHOT_ROOT = ROOT / "docs" / "screenshots"


def _out_dir() -> Path:
    override = os.environ.get("CALLENS_SCREENSHOT_DIR", "").strip()
    if override:
        path = Path(override)
        return path if path.is_absolute() else ROOT / path
    return _SCREENSHOT_ROOT


def _pdf_path(out_dir: Path) -> Path:
    name = os.environ.get("CALLENS_PDF_NAME", "CallLens_Screens.pdf").strip()
    return out_dir / (name or "CallLens_Screens.pdf")

VIEWPORT_WIDTH = 1440
VIEWPORT_HEIGHT = 900
DEVICE_SCALE_FACTOR = 2
SCROLL_STEP_PX = 900

sys.path.insert(0, str(BACKEND_DIR))
from core.firebase import init_firebase  # noqa: E402


def load_frontend_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if not FRONTEND_ENV.is_file():
        return values
    for line in FRONTEND_ENV.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def sign_in_with_custom_token(api_key: str, custom_token: str) -> dict:
    url = (
        "https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken"
        f"?key={api_key}"
    )
    payload = json.dumps({"token": custom_token, "returnSecureToken": True}).encode()
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def api_json(url: str, id_token: str, method: str = "GET", body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {id_token}",
            "Content-Type": "application/json",
        },
        method=method,
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def pick_call_id(api_base: str, id_token: str) -> str:
    forced = os.environ.get("CALLENS_CALL_ID", "").strip()
    if forced:
        return forced
    payload = api_json(f"{api_base}/api/calls", id_token)
    calls = payload if isinstance(payload, list) else payload.get("calls") or []
    completed = [
        c
        for c in calls
        if c.get("processingStatus") == "Completed" and c.get("callId")
    ]
    if not completed:
        raise SystemExit("Tamamlanmış çağrı bulunamadı; CALLENS_CALL_ID verin.")
    completed.sort(key=lambda c: str(c.get("callDate") or ""), reverse=True)
    return str(completed[0]["callId"])


def pick_csat_token(api_base: str, id_token: str, call_id: str) -> str:
    link = api_json(f"{api_base}/api/calls/{call_id}/csat-link", id_token, method="POST")
    token = link.get("csatToken")
    if not isinstance(token, str) or not token.strip():
        raise SystemExit("CSAT bağlantısı oluşturulamadı.")
    return token.strip()


def sign_in_page(page, custom_token: str) -> None:
    page.goto(
        os.environ.get("CALLENS_BASE_URL", "http://127.0.0.1:5173").rstrip("/") + "/",
        wait_until="domcontentloaded",
    )
    page.wait_for_timeout(800)
    page.evaluate(
        """async (token) => {
          const { auth } = await import("/src/firebase.js");
          const { signInWithCustomToken } = await import(
            "/node_modules/.vite/deps/firebase_auth.js"
          );
          await signInWithCustomToken(auth, token);
        }""",
        custom_token,
    )


def wait_app_ready(page, *, signed_in: bool) -> None:
    page.wait_for_load_state("networkidle", timeout=60_000)
    if signed_in:
        page.get_by_role("link", name="Çağrılar").first.wait_for(timeout=60_000)
    else:
        page.get_by_role("heading", name="Giriş").wait_for(timeout=60_000)


def page_needs_scroll(page) -> bool:
    metrics = page.evaluate(
        """() => ({
          scrollHeight: Math.max(
            document.documentElement.scrollHeight,
            document.body?.scrollHeight || 0
          ),
          clientHeight: document.documentElement.clientHeight
        })"""
    )
    return int(metrics["scrollHeight"]) > int(metrics["clientHeight"]) + 4


def capture_viewport(page, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), type="png")


def capture_tiled(page, slug: str, paths: list[Path], *, out_dir: Path) -> None:
    scroll_height = page.evaluate(
        """() => Math.max(
              document.documentElement.scrollHeight,
              document.body?.scrollHeight || 0
            )"""
    )
    y = 0
    part = 1
    while y < scroll_height:
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(350)
        out = out_dir / f"{slug}-{part:02d}.png"
        capture_viewport(page, out)
        paths.append(out)
        y += SCROLL_STEP_PX
        part += 1
        scroll_height = page.evaluate(
            """() => Math.max(
                  document.documentElement.scrollHeight,
                  document.body?.scrollHeight || 0
                )"""
        )


def capture_route(
    page,
    base_url: str,
    path: str,
    slug: str,
    paths: list[Path],
    *,
    out_dir: Path,
    force_scroll: bool,
) -> None:
    page.goto(f"{base_url.rstrip('/')}{path}", wait_until="domcontentloaded")
    wait_app_ready(page, signed_in=True)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(200)
    if force_scroll or page_needs_scroll(page):
        capture_tiled(page, slug, paths, out_dir=out_dir)
    else:
        out = out_dir / f"{slug}.png"
        capture_viewport(page, out)
        paths.append(out)


def build_pdf(image_paths: list[Path], pdf_path: Path) -> None:
    writer = PdfWriter()
    for img_path in image_paths:
        with Image.open(img_path) as im:
            w_px, h_px = im.size
            buf = BytesIO()
            pdf_canvas = canvas.Canvas(buf, pagesize=(w_px, h_px))
            pdf_canvas.drawImage(ImageReader(im), 0, 0, width=w_px, height=h_px)
            pdf_canvas.save()
            buf.seek(0)
            writer.add_page(PdfReader(buf).pages[0])
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with pdf_path.open("wb") as handle:
        writer.write(handle)


def main() -> None:
    env = load_frontend_env()
    api_key = env.get("VITE_FIREBASE_API_KEY") or os.environ.get("VITE_FIREBASE_API_KEY")
    if not api_key:
        raise SystemExit("VITE_FIREBASE_API_KEY bulunamadı (frontend/.env.local).")

    base_url = os.environ.get("CALLENS_BASE_URL", "http://127.0.0.1:5173").rstrip("/")
    api_base = os.environ.get("CALLENS_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

    init_firebase()
    uid = os.environ.get("CALLENS_REVIEWER_UID", "dqbUS3EA7TgHd4DCs2DbC0jhXHj2")

    custom = auth.create_custom_token(uid)
    custom_token = custom.decode() if isinstance(custom, bytes) else str(custom)
    sign_in = sign_in_with_custom_token(api_key, custom_token)
    id_token = sign_in["idToken"]

    call_id = pick_call_id(api_base, id_token)
    csat_token = pick_csat_token(api_base, id_token, call_id)

    out_dir = _out_dir()
    pdf_path = _pdf_path(out_dir)
    order: list[Path] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        # Login (oturumsuz)
        guest = browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            device_scale_factor=DEVICE_SCALE_FACTOR,
        )
        login_page = guest.new_page()
        login_page.goto(f"{base_url}/", wait_until="domcontentloaded")
        wait_app_ready(login_page, signed_in=False)
        login_path = out_dir / "01-giris.png"
        capture_viewport(login_page, login_path)
        order.append(login_path)
        guest.close()

        auth_context = browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            device_scale_factor=DEVICE_SCALE_FACTOR,
        )
        page = auth_context.new_page()
        sign_in_page(page, custom_token)
        wait_app_ready(page, signed_in=True)

        routes = [
            ("/calls", "02-cagrilar", False),
            ("/calls/upload", "03-cagri-yukle", False),
            (f"/calls/{call_id}", "04-cagri-detay", True),
            ("/questions", "05-sorular", False),
            ("/representatives", "06-temsilciler", False),
            ("/performance", "07-performans", False),
        ]
        for path, slug, force_scroll in routes:
            capture_route(
                page,
                base_url,
                path,
                slug,
                order,
                out_dir=out_dir,
                force_scroll=force_scroll,
            )

        auth_context.close()

        csat_context = browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            device_scale_factor=DEVICE_SCALE_FACTOR,
        )
        csat_page = csat_context.new_page()
        csat_page.goto(f"{base_url}/csat/{csat_token}", wait_until="domcontentloaded")
        csat_page.wait_for_load_state("networkidle", timeout=60_000)
        csat_path = out_dir / "08-csat.png"
        capture_viewport(csat_page, csat_path)
        order.append(csat_path)
        csat_context.close()
        browser.close()

    build_pdf(order, pdf_path)
    print(f"PNG: {out_dir} ({len(order)} dosya)")
    print(f"PDF: {pdf_path}")
    print(f"callId={call_id}")


if __name__ == "__main__":
    main()