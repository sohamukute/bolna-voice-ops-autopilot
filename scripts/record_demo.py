"""Record a crisp, silent, captioned ~60s walkthrough of the Voice-Ops Console.

Captures real browser frames with Playwright + system Google Chrome and encodes
H.264 MP4 + compact README GIF via system /usr/bin/ffmpeg (no extra downloads).
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"
BASE_URL = "http://127.0.0.1:8000"

HUD_JS = """
() => {
  if (document.getElementById('demo-hud')) return;
  const style = document.createElement('style');
  style.textContent = `
    #demo-hud {
      position: fixed; left: 0; right: 0; bottom: 0; height: 46px;
      background: rgba(10, 10, 12, 0.96); border-top: 1px solid #27272a;
      display: flex; align-items: center; gap: 12px; padding: 0 20px;
      z-index: 99999; font-family: Inter, system-ui, -apple-system, sans-serif;
      color: #f4f4f5; font-size: 13.5px; letter-spacing: -0.01em;
      pointer-events: none;
    }
    #demo-hud-ts {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px; font-weight: 600; color: #60a5fa;
      background: rgba(59, 130, 246, 0.14); border: 1px solid rgba(59, 130, 246, 0.35);
      padding: 3px 8px; border-radius: 4px; white-space: nowrap;
    }
    #demo-hud-bar {
      position: fixed; left: 0; bottom: 45px; height: 2px; background: #3b82f6;
      z-index: 100000; width: 0%; pointer-events: none;
    }
    #demo-cursor {
      position: fixed; width: 14px; height: 14px; border-radius: 50%;
      background: rgba(59, 130, 246, 0.88); border: 2px solid #ffffff;
      box-shadow: 0 0 0 4px rgba(59, 130, 246, 0.25);
      z-index: 100001; pointer-events: none;
      transform: translate(-50%, -50%);
      left: 720px; top: 450px;
    }
    #demo-cursor.click { transform: translate(-50%, -50%) scale(0.7); background: #ffffff; border-color: #3b82f6; }
    body { padding-bottom: 56px !important; }
  `;
  document.head.appendChild(style);

  const bar = document.createElement('div');
  bar.id = 'demo-hud-bar';
  document.body.appendChild(bar);

  const hud = document.createElement('div');
  hud.id = 'demo-hud';
  hud.innerHTML = `<span id="demo-hud-ts">00:00</span><span id="demo-hud-txt"></span>`;
  document.body.appendChild(hud);

  const cur = document.createElement('div');
  cur.id = 'demo-cursor';
  document.body.appendChild(cur);
}
"""


class FrameRecorder:
    def __init__(self, page: Page, out_dir: Path) -> None:
        self.page = page
        self.out_dir = out_dir
        self.idx = 0
        self.entries: list[tuple[Path, float]] = []
        self.cur_x = 720.0
        self.cur_y = 450.0

    def snap(self, duration: float) -> None:
        fp = self.out_dir / f"f_{self.idx:04d}.png"
        self.idx += 1
        self.page.screenshot(path=str(fp), type="png", animations="disabled")
        self.entries.append((fp, max(0.05, duration)))

    def set_hud(self, ts_label: str, text: str, pct: float) -> None:
        self.page.evaluate(
            "([ts, txt, p]) => {"
            "document.getElementById('demo-hud-ts').textContent = ts;"
            "document.getElementById('demo-hud-txt').textContent = txt;"
            "document.getElementById('demo-hud-bar').style.width = p + '%';"
            "}",
            [ts_label, text, pct],
        )

    def hold(self, seconds: float) -> None:
        self.snap(seconds)

    def smooth_scroll(self, target_y: int, steps: int = 8, step_dur: float = 0.075) -> None:
        cur_y = float(self.page.evaluate("() => window.scrollY"))
        for i in range(1, steps + 1):
            t = i / steps
            eased = 1 - (1 - t) ** 3
            ny = cur_y + (target_y - cur_y) * eased
            self.page.evaluate("(y) => window.scrollTo(0, y)", ny)
            self.snap(step_dur)

    def move_and_click(self, selector: str, steps: int = 7) -> None:
        loc = self.page.locator(selector).first
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        if box:
            tx = box["x"] + box["width"] / 2
            ty = box["y"] + box["height"] / 2
            sx, sy = self.cur_x, self.cur_y
            for i in range(1, steps + 1):
                t = i / steps
                eased = 1 - (1 - t) ** 3
                nx = sx + (tx - sx) * eased
                ny = sy + (ty - sy) * eased
                self.page.evaluate(
                    "([x, y]) => { const c = document.getElementById('demo-cursor'); c.style.left = x+'px'; c.style.top = y+'px'; }",
                    [nx, ny],
                )
                self.snap(0.06)
            self.cur_x, self.cur_y = tx, ty
            self.page.evaluate("() => document.getElementById('demo-cursor').classList.add('click')")
            self.snap(0.11)
            self.page.evaluate("() => document.getElementById('demo-cursor').classList.remove('click')")
        loc.click()
        time.sleep(0.15)
        self.snap(0.30)

    def write_concat(self, concat_path: Path) -> float:
        lines = []
        total = 0.0
        for fp, dur in self.entries:
            lines.append(f"file '{fp}'")
            lines.append(f"duration {dur:.3f}")
            total += dur
        # ffmpeg concat demuxer requires repeating the final file without duration
        lines.append(f"file '{self.entries[-1][0]}'")
        concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return total


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="bolna_demo_"))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path="/usr/bin/google-chrome",
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.goto(BASE_URL, wait_until="networkidle")
            page.wait_for_selector("#ov-confusion", timeout=10_000)
            time.sleep(0.4)
            page.evaluate(HUD_JS)

            rec = FrameRecorder(page, tmp_dir)

            # 0-8s: Problem & Overview top
            rec.set_hud(
                "01 / 07 · PROBLEM",
                "Downstream of RootCauseClaude: turn voice-call anomalies into verified, reversible config diffs.",
                14,
            )
            rec.hold(7.2)

            # 8-19s: 18-campaign scorecard + filter
            rec.set_hud(
                "02 / 07 · DETECTOR",
                "5,400 synthetic calls, 18 campaigns. SQL + drift detector runs at 0 LLM tokens: TP=12, FP=1, FN=1, TN=4.",
                28,
            )
            rec.smooth_scroll(620)
            rec.hold(2.4)
            rec.move_and_click("#scorecard-filters button:has-text('FP / FN')")
            rec.hold(3.4)
            rec.move_and_click("#scorecard-filters button:has-text('All')")
            rec.hold(1.6)
            rec.smooth_scroll(0)

            # 19-30s: Incidents -> cmp_usedcar_inspect PR diff
            rec.set_hud(
                "03 / 07 · CONFIG DIFF",
                "Single-writer config diff (v1.0 -> v1.1-draft) with SQLite fencing token #1. Immutable v1.0 stays untouched.",
                43,
            )
            rec.move_and_click("button.nav-item[data-view='incidents']")
            rec.move_and_click("#inc-list .inc-item[data-cid='cmp_usedcar_inspect']")
            rec.smooth_scroll(0, steps=4, step_dur=0.06)
            rec.hold(6.8)

            # 30-41s: Eval latency histogram + Canary rollback chart
            rec.set_hud(
                "04 / 07 · ROLLBACK",
                "Held-out replay passed (-82.1%), then 10% canary tripped repeat=0.46 & success=0.54 -> rolled back to v1.0.",
                57,
            )
            max_y = int(page.evaluate("() => Math.max(0, document.body.scrollHeight - window.innerHeight)"))
            rec.smooth_scroll(max_y, steps=10, step_dur=0.075)
            rec.hold(8.2)

            # 41-49s: cmp_bfsi_collections semantic judge blocker
            rec.set_hud(
                "05 / 07 · SEMANTIC JUDGE",
                "Semantic judge caught Hinglish hedges ('salary aane pe dekhta hoon') missed by regex -> AWAITING_HUMAN.",
                71,
            )
            rec.smooth_scroll(0, steps=6, step_dur=0.065)
            rec.move_and_click("#inc-list .inc-item[data-cid='cmp_bfsi_collections']")
            rec.smooth_scroll(580, steps=7, step_dur=0.065)
            rec.hold(4.8)

            # 49-56s: Cost & Tokens + Bolna-scale projection
            rec.set_hud(
                "06 / 07 · COST & SCALE",
                "Mock: 37,911 tok ($0.1377 EST.), 0% cache (<1,024 tok). At 1.5M calls/day: $0.67/d base vs $247.50/d per-call LLM.",
                86,
            )
            rec.smooth_scroll(0, steps=4, step_dur=0.06)
            rec.move_and_click("button.nav-item[data-view='cost']")
            rec.hold(5.2)

            # 56-64s: 7-way Ablations + Live Gemini proof
            rec.set_hud(
                "07 / 07 · LIVE GEMINI",
                "7-way ablation: SQL rules match recall at $0. Live Gemini (21,817 MEASURED tok, $0.0309) caught hedges & overconfidence.",
                100,
            )
            rec.move_and_click("button.nav-item[data-view='ablations']")
            rec.hold(3.4)
            rec.move_and_click("button.nav-item[data-view='artifacts']")
            rec.move_and_click("#art-tabs button[data-art='live_gemini_run.md']")
            rec.hold(3.8)

            context.close()
            browser.close()

        concat_path = tmp_dir / "concat.txt"
        total_s = rec.write_concat(concat_path)
        print(f"Captured {rec.idx} crisp frames covering {total_s:.1f}s")

        mp4_out = ARTIFACTS / "demo_walkthrough.mp4"
        gif_out = ARTIFACTS / "demo_preview.gif"

        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path),
                "-vf", "fps=24,format=yuv420p",
                "-c:v", "libx264", "-preset", "slow", "-crf", "22",
                "-movflags", "+faststart", "-an", str(mp4_out),
            ],
            check=True,
        )

        # Compact inline GIF for README auto-play (every 2s -> ultra readable, tiny size)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(mp4_out),
                "-vf", "fps=2,scale=860:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=96:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3",
                "-loop", "0", str(gif_out),
            ],
            check=True,
        )

        print(f"MP4: {mp4_out} ({mp4_out.stat().st_size / (1024 * 1024):.2f} MB)")
        print(f"GIF: {gif_out} ({gif_out.stat().st_size / (1024 * 1024):.2f} MB)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
