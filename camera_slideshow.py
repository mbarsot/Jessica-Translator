#!/usr/bin/env python3.12
"""
Camera Slideshow Viewer
Cycles through a list of IP cameras, displaying each feed for 10 seconds.
Cameras are accessed via RTSP using credentials provided.
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import cv2
import numpy as np
from PIL import Image, ImageTk
import queue


# ── Camera list ──────────────────────────────────────────────────────────────
CAMERAS = [
    {"label": "Camera 1", "ip": "10.15.0.118", "user": "admin", "password": "@dmin-4742"},
    {"label": "Camera 2", "ip": "10.15.0.101", "user": "admin", "password": "@dmin-4742"},
]

DISPLAY_SECONDS = 10   # seconds each camera is shown
FRAME_TIMEOUT   = 5    # seconds to wait for a frame before marking as offline


def rtsp_url(cam: dict) -> str:
    """Build an RTSP URL for common IP cameras (tries main stream first)."""
    return (
        f"rtsp://{cam['user']}:{cam['password']}@{cam['ip']}/stream1"
    )


def http_snapshot_url(cam: dict) -> str:
    """Fallback: MJPEG snapshot URL used by many Hikvision / Dahua cameras."""
    return (
        f"http://{cam['user']}:{cam['password']}@{cam['ip']}/cgi-bin/snapshot.cgi"
    )


# ── Frame-grabber thread ──────────────────────────────────────────────────────
class CameraGrabber(threading.Thread):
    """Opens a camera stream and pushes frames to a queue."""

    def __init__(self, cam: dict, frame_queue: queue.Queue, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.cam = cam
        self.frame_queue = frame_queue
        self.stop_event = stop_event

    def run(self):
        url = rtsp_url(self.cam)
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, FRAME_TIMEOUT * 1000)
        cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, FRAME_TIMEOUT * 1000)

        connected = cap.isOpened()

        while not self.stop_event.is_set():
            if not connected:
                # Put a sentinel so the UI can show "offline"
                if self.frame_queue.empty():
                    self.frame_queue.put(None)
                time.sleep(1)
                # Try to reconnect
                cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                connected = cap.isOpened()
                continue

            ret, frame = cap.read()
            if not ret:
                connected = False
                cap.release()
                continue

            # Keep only the latest frame
            if not self.frame_queue.empty():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put(frame)

        cap.release()


# ── Main application window ───────────────────────────────────────────────────
class CameraSlideshowApp:

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Camera Slideshow Viewer")
        self.root.configure(bg="black")
        self.root.geometry("1280x760")
        self.root.resizable(True, True)

        self._build_ui()

        self.cameras = list(CAMERAS)   # mutable list – can grow at runtime
        self.current_index = 0
        self.grabber: CameraGrabber | None = None
        self.stop_event = threading.Event()
        self.frame_queue: queue.Queue = queue.Queue(maxsize=2)

        self._countdown = DISPLAY_SECONDS
        self._slideshow_running = False

        self._start_slideshow()

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        # Top bar
        top = tk.Frame(self.root, bg="#1a1a1a", height=40)
        top.pack(fill=tk.X, side=tk.TOP)

        self.lbl_title = tk.Label(
            top, text="", font=("Helvetica", 14, "bold"),
            fg="white", bg="#1a1a1a", anchor="w", padx=12
        )
        self.lbl_title.pack(side=tk.LEFT, fill=tk.Y)

        self.lbl_timer = tk.Label(
            top, text="", font=("Helvetica", 14),
            fg="#aaaaaa", bg="#1a1a1a", anchor="e", padx=12
        )
        self.lbl_timer.pack(side=tk.RIGHT, fill=tk.Y)

        # Progress bar
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Slideshow.Horizontal.TProgressbar",
            troughcolor="#333333", background="#00aaff",
            thickness=4
        )
        self.progress = ttk.Progressbar(
            self.root, style="Slideshow.Horizontal.TProgressbar",
            orient=tk.HORIZONTAL, mode="determinate",
            maximum=DISPLAY_SECONDS, value=DISPLAY_SECONDS
        )
        self.progress.pack(fill=tk.X, side=tk.TOP)

        # Video canvas
        self.canvas = tk.Canvas(self.root, bg="black", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self._canvas_image_id = None

        # Status label (offline / connecting)
        self.lbl_status = tk.Label(
            self.canvas, text="", font=("Helvetica", 18),
            fg="#ff4444", bg="black"
        )
        self.lbl_status.place(relx=0.5, rely=0.5, anchor="center")

        # Bottom nav bar
        nav = tk.Frame(self.root, bg="#111111", height=36)
        nav.pack(fill=tk.X, side=tk.BOTTOM)

        tk.Button(
            nav, text="◀  Prev", command=self._prev_camera,
            bg="#222222", fg="white", relief=tk.FLAT,
            activebackground="#333333", activeforeground="white",
            font=("Helvetica", 11), padx=16, pady=4
        ).pack(side=tk.LEFT, padx=4, pady=3)

        tk.Button(
            nav, text="Next  ▶", command=self._next_camera,
            bg="#222222", fg="white", relief=tk.FLAT,
            activebackground="#333333", activeforeground="white",
            font=("Helvetica", 11), padx=16, pady=4
        ).pack(side=tk.RIGHT, padx=4, pady=3)

        self.lbl_index = tk.Label(
            nav, text="", font=("Helvetica", 11),
            fg="#aaaaaa", bg="#111111"
        )
        self.lbl_index.pack(side=tk.LEFT, padx=8)

        self.root.bind("<Left>",  lambda _e: self._prev_camera())
        self.root.bind("<Right>", lambda _e: self._next_camera())

    # ── Slideshow logic ───────────────────────────────────────────────────────

    def _start_slideshow(self):
        self._slideshow_running = True
        self._load_camera(self.current_index)
        self._schedule_next()

    def _load_camera(self, index: int):
        """Stop current grabber and start a new one for the given camera."""
        # Stop existing grabber
        if self.grabber is not None:
            self.stop_event.set()
            self.grabber.join(timeout=3)

        # Clear queue
        while not self.frame_queue.empty():
            try:
                self.frame_queue.get_nowait()
            except queue.Empty:
                break

        cam = self.cameras[index]
        self.lbl_title.config(text=f"{cam['label']}  –  {cam['ip']}")
        self.lbl_status.config(text="Connecting…")
        self._canvas_clear()

        self.stop_event = threading.Event()
        self.frame_queue = queue.Queue(maxsize=2)
        self.grabber = CameraGrabber(cam, self.frame_queue, self.stop_event)
        self.grabber.start()

        self._countdown = DISPLAY_SECONDS
        self._update_nav()
        self._poll_frame()

    def _poll_frame(self):
        """Pull frames from the queue and render them on the canvas."""
        if not self._slideshow_running:
            return
        try:
            frame = self.frame_queue.get_nowait()
            if frame is None:
                self.lbl_status.config(text=f"Camera offline\n{self.cameras[self.current_index]['ip']}")
                self._canvas_clear()
            else:
                self._render_frame(frame)
                self.lbl_status.config(text="")
        except queue.Empty:
            pass

        self.root.after(40, self._poll_frame)   # ~25 fps UI refresh

    def _render_frame(self, frame: np.ndarray):
        """Convert an OpenCV frame and display it on the canvas."""
        cw = self.canvas.winfo_width()  or 1280
        ch = self.canvas.winfo_height() or 720

        fh, fw = frame.shape[:2]
        scale = min(cw / fw, ch / fh)
        nw, nh = int(fw * scale), int(fh * scale)

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb).resize((nw, nh), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)

        x, y = cw // 2, ch // 2
        if self._canvas_image_id is None:
            self._canvas_image_id = self.canvas.create_image(x, y, image=photo, anchor="center")
        else:
            self.canvas.coords(self._canvas_image_id, x, y)
            self.canvas.itemconfig(self._canvas_image_id, image=photo)
        # Keep a reference so GC doesn't collect it
        self.canvas._photo = photo  # noqa: SLF001

    def _canvas_clear(self):
        if self._canvas_image_id is not None:
            self.canvas.delete(self._canvas_image_id)
            self._canvas_image_id = None

    # ── Countdown / auto-advance ──────────────────────────────────────────────

    def _schedule_next(self):
        self._tick()

    def _tick(self):
        if not self._slideshow_running:
            return
        self.lbl_timer.config(text=f"{self._countdown}s")
        self.progress["value"] = self._countdown
        self._countdown -= 1
        if self._countdown < 0:
            self._advance()
        else:
            self.root.after(1000, self._tick)

    def _advance(self):
        self.current_index = (self.current_index + 1) % len(self.cameras)
        self._load_camera(self.current_index)
        self._schedule_next()

    # ── Manual navigation ─────────────────────────────────────────────────────

    def _next_camera(self):
        self.root.after_cancel_all = True   # flag; _tick will still run once
        self._slideshow_running = False
        self.current_index = (self.current_index + 1) % len(self.cameras)
        self._slideshow_running = True
        self._load_camera(self.current_index)
        self._schedule_next()

    def _prev_camera(self):
        self._slideshow_running = False
        self.current_index = (self.current_index - 1) % len(self.cameras)
        self._slideshow_running = True
        self._load_camera(self.current_index)
        self._schedule_next()

    def _update_nav(self):
        self.lbl_index.config(
            text=f"Camera {self.current_index + 1} / {len(self.cameras)}"
        )


# ── Entry point ───────────────────────────────────────────────────────────────
def main():
    root = tk.Tk()
    app = CameraSlideshowApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (
        app.stop_event.set(),
        root.destroy()
    ))
    root.mainloop()


if __name__ == "__main__":
    main()
