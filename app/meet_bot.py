import asyncio
import base64
import logging
from pathlib import Path
from typing import Optional

from playwright.async_api import Page, async_playwright

from app.config import settings

logger = logging.getLogger(__name__)

# Injected BEFORE Google Meet loads.
# Hooks RTCPeerConnection incoming audio tracks into a single Web Audio API mixer
# and streams WebM/Opus audio chunks directly back to Python.
# Works 100% natively on Windows, macOS, and Linux — zero audio drivers or Docker required!
WEBRTC_AUDIO_CAPTURE_SCRIPT = """
(() => {
  if (window.__interviewRecorderInstalled) return;
  window.__interviewRecorderInstalled = true;

  let audioCtx = null;
  let destination = null;
  let mediaRecorder = null;
  const connectedTrackIds = new Set();

  function ensureMixer() {
    if (!audioCtx) {
      const AudioContextCls = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AudioContextCls();
      destination = audioCtx.createMediaStreamDestination();
    }
    if (audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {});
    }
  }

  function attachAudioTrack(track) {
    if (!track || track.kind !== 'audio' || connectedTrackIds.has(track.id)) return;
    try {
      ensureMixer();
      connectedTrackIds.add(track.id);
      const stream = new MediaStream([track]);
      const source = audioCtx.createMediaStreamSource(stream);
      source.connect(destination);
      track.addEventListener('ended', () => {
        connectedTrackIds.delete(track.id);
        try { source.disconnect(); } catch (_) {}
      });
    } catch (e) {
      console.warn('[Recorder] Failed to attach track:', e);
    }
  }

  // Hook RTCPeerConnection to intercept all remote participant audio tracks
  const OrigRTCPeerConnection = window.RTCPeerConnection;
  if (OrigRTCPeerConnection) {
    window.RTCPeerConnection = function (...args) {
      const pc = new OrigRTCPeerConnection(...args);
      pc.addEventListener('track', (event) => {
        if (event.track && event.track.kind === 'audio') {
          attachAudioTrack(event.track);
        }
        if (event.streams) {
          event.streams.forEach((s) => s.getAudioTracks().forEach(attachAudioTrack));
        }
      });
      return pc;
    };
    window.RTCPeerConnection.prototype = OrigRTCPeerConnection.prototype;
    Object.setPrototypeOf(window.RTCPeerConnection, OrigRTCPeerConnection);
  }

  window.__startMeetingAudioRecording = () => {
    ensureMixer();
    if (mediaRecorder && mediaRecorder.state === 'recording') return true;

    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : 'audio/webm';

    mediaRecorder = new MediaRecorder(destination.stream, {
      mimeType,
      audioBitsPerSecond: 64000,
    });

    mediaRecorder.ondataavailable = async (event) => {
      if (event.data && event.data.size > 0 && window.__onAudioChunk) {
        const buffer = await event.data.arrayBuffer();
        const bytes = new Uint8Array(buffer);
        let binary = '';
        const chunkSize = 0x8000;
        for (let i = 0; i < bytes.length; i += chunkSize) {
          binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
        }
        await window.__onAudioChunk(btoa(binary));
      }
    };

    mediaRecorder.start(3000); // Emit a chunk every 3 seconds
    return true;
  };

  window.__stopMeetingAudioRecording = () => {
    return new Promise((resolve) => {
      if (!mediaRecorder || mediaRecorder.state === 'inactive') {
        resolve(true);
        return;
      }
      mediaRecorder.addEventListener('stop', () => resolve(true), { once: true });
      try {
        mediaRecorder.stop();
      } catch (_) {
        resolve(true);
      }
    });
  };
})();
"""


class MeetRecorderBot:
    """
    Cross-platform self-hosted Google Meet bot (Windows, macOS, Linux).
    Joins Google Meet via Playwright Chromium, mutes mic/cam, captures WebRTC
    meeting audio directly inside the browser (no PulseAudio/BlackHole/VB-Cable needed),
    and exits automatically when the interview finishes.
    """

    def __init__(self, job_id: str, meet_url: str) -> None:
        self.job_id = job_id
        self.meet_url = meet_url
        self.output_path = str(Path(settings.recordings_dir) / f"{self.job_id}.webm")
        self.diagnostic_screenshot_path: Optional[str] = None
        self._chunk_count = 0

    async def _save_diagnostic_screenshot(self, page: Page) -> None:
        try:
            Path(settings.reports_dir).mkdir(parents=True, exist_ok=True)
            shot_path = Path(settings.reports_dir) / f"{self.job_id}_join_error.png"
            await page.screenshot(path=str(shot_path), full_page=False)
            self.diagnostic_screenshot_path = str(shot_path)
            logger.info("[%s] Saved diagnostic screenshot -> %s", self.job_id, shot_path)
        except Exception as exc:
            logger.warning("[%s] Could not save diagnostic screenshot: %s", self.job_id, exc)

    async def _dismiss_prejoin_prompts(self, page: Page) -> None:
        for label in ("Got it", "Continue without microphone and camera", "Dismiss"):
            try:
                btn = page.get_by_role("button", name=label)
                if await btn.count() > 0 and await btn.first.is_visible():
                    await btn.first.click(timeout=2000)
                    await asyncio.sleep(0.5)
            except Exception:
                pass

    async def _mute_mic_and_camera(self, page: Page) -> None:
        for selector in (
            'button[aria-label*="Turn off microphone" i]',
            'div[aria-label*="Turn off microphone" i]',
            'button[aria-label*="Turn off camera" i]',
            'div[aria-label*="Turn off camera" i]',
        ):
            try:
                el = page.locator(selector).first
                if await el.is_visible(timeout=1500):
                    await el.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

    async def _fill_guest_name_if_needed(self, page: Page) -> None:
        for selector in (
            'input[placeholder*="Your name" i]',
            'input[aria-label*="Your name" i]',
        ):
            try:
                inp = page.locator(selector).first
                if await inp.is_visible(timeout=2000):
                    await inp.fill(settings.bot_display_name)
                    await asyncio.sleep(0.3)
                    return
            except Exception:
                pass

    async def _click_join_button(self, page: Page) -> bool:
        for label in ("Join now", "Ask to join", "Switch here"):
            try:
                btn = page.get_by_role("button", name=label)
                if await btn.count() > 0 and await btn.first.is_visible(timeout=2000):
                    await btn.first.click()
                    logger.info("[%s] Clicked '%s'", self.job_id, label)
                    return True
            except Exception:
                pass
        return False

    async def _is_in_meeting(self, page: Page) -> bool:
        try:
            leave_btn = page.locator('button[aria-label*="Leave call" i]').first
            return await leave_btn.is_visible(timeout=1000)
        except Exception:
            return False

    async def _has_meeting_ended(self, page: Page) -> bool:
        end_phrases = (
            "You've left the meeting",
            "Return to home screen",
            "You've been removed from the meeting",
            "The call ended",
            "No one else is here",
        )
        try:
            body_text = await page.inner_text("body")
            return any(phrase.lower() in body_text.lower() for phrase in end_phrases)
        except Exception:
            return False

    async def _get_participant_count(self, page: Page) -> Optional[int]:
        selectors = [
            'button[aria-label*="Show everyone" i]',
            'div[aria-label*="Participants" i]',
        ]
        for sel in selectors:
            try:
                el = page.locator(sel).first
                if await el.is_visible(timeout=500):
                    text = (await el.inner_text()).strip()
                    digits = "".join(ch for ch in text if ch.isdigit())
                    if digits:
                        return int(digits)
            except Exception:
                pass
        return None

    async def join_and_record(self) -> str:
        """
        Joins Google Meet, records WebRTC audio to .webm until the call ends,
        and returns the recorded file path.
        """
        Path(settings.recordings_dir).mkdir(parents=True, exist_ok=True)
        out_file = open(self.output_path, "wb")

        storage_state_path = Path(settings.meet_storage_state_file)
        use_storage_state = storage_state_path.exists()

        async def handle_audio_chunk(b64_data: str) -> None:
            raw = base64.b64decode(b64_data)
            out_file.write(raw)
            out_file.flush()
            self._chunk_count += 1

        async with async_playwright() as p:
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
                "--mute-audio",  # Keeps client's PC speakers silent while Web Audio API captures audio
                "--window-size=1200,720",
            ]
            if settings.bot_background_mode:
                launch_args.append("--window-position=-2400,-2400")

            browser = await p.chromium.launch(
                headless=False,
                args=launch_args,
            )
            context_kwargs = {
                "viewport": {"width": 1200, "height": 720},
                "permissions": ["microphone", "camera"],
            }
            if use_storage_state:
                context_kwargs["storage_state"] = str(storage_state_path)

            context = await browser.new_context(**context_kwargs)
            await context.add_init_script(WEBRTC_AUDIO_CAPTURE_SCRIPT)
            page = await context.new_page()
            await page.expose_function("__onAudioChunk", handle_audio_chunk)

            try:
                logger.info("[%s] Joining Google Meet: %s", self.job_id, self.meet_url)
                await page.goto(self.meet_url, wait_until="domcontentloaded", timeout=45000)
                await asyncio.sleep(4)

                joined_click = False
                for attempt in range(3):
                    await self._dismiss_prejoin_prompts(page)
                    await self._mute_mic_and_camera(page)
                    await self._fill_guest_name_if_needed(page)
                    joined_click = await self._click_join_button(page)
                    if joined_click:
                        break
                    await asyncio.sleep(2)

                if not joined_click:
                    await self._save_diagnostic_screenshot(page)
                    raise RuntimeError(
                        "Could not find 'Join now' or 'Ask to join' button. "
                        "View the diagnostic screenshot, or sign in via Settings if your org blocks guests."
                    )

                # Wait up to 10 minutes to be admitted from the waiting room
                admitted = False
                for _ in range(120):
                    if await self._is_in_meeting(page):
                        admitted = True
                        break
                    if await self._has_meeting_ended(page):
                        await self._save_diagnostic_screenshot(page)
                        raise RuntimeError("Meeting ended or admission was denied before joining.")
                    await asyncio.sleep(5)

                if not admitted:
                    await self._save_diagnostic_screenshot(page)
                    raise RuntimeError("Timed out waiting to be admitted into Google Meet.")

                logger.info("[%s] Admitted into meeting. Starting in-browser WebRTC audio recording.", self.job_id)
                await page.evaluate("window.__startMeetingAudioRecording()")

                max_seconds = settings.max_meeting_duration_minutes * 60
                elapsed = 0
                alone_seconds = 0
                poll_step = 5

                while elapsed < max_seconds:
                    await asyncio.sleep(poll_step)
                    elapsed += poll_step

                    if await self._has_meeting_ended(page) or not await self._is_in_meeting(page):
                        logger.info("[%s] Meeting ended detected.", self.job_id)
                        break

                    count = await self._get_participant_count(page)
                    if count is not None and count <= 1:
                        alone_seconds += poll_step
                        if alone_seconds >= settings.empty_room_timeout_seconds:
                            logger.info(
                                "[%s] Only bot left in room for %ss. Leaving call.",
                                self.job_id,
                                alone_seconds,
                            )
                            break
                    else:
                        alone_seconds = 0

                try:
                    await page.evaluate("window.__stopMeetingAudioRecording()")
                    await asyncio.sleep(1.5)
                except Exception:
                    pass

                try:
                    leave_btn = page.locator('button[aria-label*="Leave call" i]').first
                    if await leave_btn.is_visible(timeout=1000):
                        await leave_btn.click()
                except Exception:
                    pass

            finally:
                out_file.close()
                await context.close()
                await browser.close()

        if not Path(self.output_path).exists() or Path(self.output_path).stat().st_size < 1024:
            raise RuntimeError(
                "No meeting audio was captured (recording file is empty). "
                "Verify participants spoke during the call."
            )

        logger.info(
            "[%s] Captured %d audio chunks -> %s",
            self.job_id,
            self._chunk_count,
            self.output_path,
        )
        return self.output_path
