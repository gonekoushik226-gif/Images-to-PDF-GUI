"""
Image Folder -> PDF Converter (GUI version)
---------------------------------------------
A small window: paste a folder path directly, OR click Browse to pick
one. Choose how to order the images (by name, modification date, or
creation date), then combine them into a single PDF. Non-image files
are ignored automatically.

Setup (one-time):
    pip install Pillow
    (Linux only, if tkinter is missing: sudo apt install python3-tk)

Run:
    python images_to_pdf_gui.py
"""

import re
import sys
import queue
import threading
import tkinter as tk
from tkinter import filedialog, scrolledtext
from pathlib import Path
from PIL import Image, ImageOps

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".tif", ".webp"}

# A true "creation time" is only reported by the OS on Windows and macOS.
# On Linux, st_ctime is the last metadata-change time, not creation time --
# it's the closest available stand-in, not a guaranteed creation date.
CREATION_TIME_RELIABLE = sys.platform in ("win32", "darwin")


def find_images(folder: Path):
    """Return image files in the folder (unsorted)."""
    return [
        f for f in folder.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ]


def natural_name_key(path: Path):
    """Name sort that treats digit runs as numbers, so img2 comes before img10."""
    return [int(chunk) if chunk.isdigit() else chunk.lower()
            for chunk in re.split(r"(\d+)", path.name)]


def get_creation_time(path: Path) -> float:
    stat = path.stat()
    return getattr(stat, "st_birthtime", stat.st_ctime)


def sort_images(images, method: str):
    if method == "name":
        return sorted(images, key=natural_name_key)
    if method == "modified":
        return sorted(images, key=lambda f: f.stat().st_mtime)
    if method == "created":
        return sorted(images, key=get_creation_time)
    raise ValueError(f"Unknown sort method: {method}")


def load_image(path: Path, log):
    """Open an image file safely; return None (and log a warning) if it can't be read."""
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img)  # fixes sideways phone photos
        if img.mode != "RGB":
            img = img.convert("RGB")
        return img
    except Exception as e:
        log(f"  Skipping '{path.name}' -- couldn't open it as an image ({e})")
        return None


def unique_output_path(folder: Path, name: str = "Combined_Images.pdf") -> Path:
    """Avoid overwriting an existing PDF by adding a number if needed."""
    candidate = folder / name
    counter = 1
    while candidate.exists():
        candidate = folder / f"Combined_Images_{counter}.pdf"
        counter += 1
    return candidate


class App:
    def __init__(self, root):
        self.root = root
        root.title("Images to PDF")
        root.geometry("540x500")

        pad = {"padx": 10, "pady": 6}

        tk.Label(root, text="Folder path:").pack(anchor="w", **pad)

        path_frame = tk.Frame(root)
        path_frame.pack(fill="x", padx=10)
        self.path_var = tk.StringVar()
        self.path_entry = tk.Entry(path_frame, textvariable=self.path_var)
        self.path_entry.pack(side="left", fill="x", expand=True, ipady=3)
        tk.Button(path_frame, text="Browse...", command=self.browse).pack(side="left", padx=(6, 0))

        tk.Label(root, text="Sort by:").pack(anchor="w", **pad)
        sort_frame = tk.Frame(root)
        sort_frame.pack(anchor="w", padx=10)
        self.sort_var = tk.StringVar(value="modified")
        tk.Radiobutton(sort_frame, text="Name", variable=self.sort_var, value="name").pack(side="left")
        tk.Radiobutton(sort_frame, text="Modified date/time", variable=self.sort_var, value="modified").pack(side="left")
        tk.Radiobutton(sort_frame, text="Created date/time", variable=self.sort_var, value="created").pack(side="left")

        self.create_btn = tk.Button(root, text="Create PDF", command=self.start_conversion)
        self.create_btn.pack(pady=10)

        tk.Label(root, text="Status:").pack(anchor="w", **pad)
        self.log_box = scrolledtext.ScrolledText(root, height=14, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Tkinter widgets may only be touched from the main thread. The
        # conversion runs on a background thread so the window doesn't
        # freeze; it only ever pushes onto this queue. poll_queue (run via
        # root.after, i.e. on the main thread) is what actually updates
        # the widgets.
        self.msg_queue = queue.Queue()
        self.root.after(100, self.poll_queue)

    def browse(self):
        folder = filedialog.askdirectory(title="Select folder with images")
        if folder:
            self.path_var.set(folder)

    def poll_queue(self):
        try:
            while True:
                item = self.msg_queue.get_nowait()
                if item is None:  # sentinel: background thread is done
                    self.create_btn.config(state="normal")
                else:
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", item + "\n")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def log(self, message):
        """Safe to call from the background thread -- only ever queues text."""
        self.msg_queue.put(message)

    def start_conversion(self):
        raw_path = self.path_var.get().strip().strip('"').strip("'")
        if not raw_path:
            self.log("Please paste a folder path or click Browse first.")
            return
        self.create_btn.config(state="disabled")
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        method = self.sort_var.get()
        threading.Thread(target=self.run_conversion, args=(raw_path, method), daemon=True).start()

    def run_conversion(self, raw_path, method):
        """Runs on a background thread -- must only touch the GUI via self.log()."""
        try:
            folder = Path(raw_path).expanduser()

            if not folder.is_dir():
                self.log(f"'{folder}' is not a valid folder. Check the path and try again.")
                return

            images = find_images(folder)
            if not images:
                self.log("No image files found in that folder.")
                return

            if method == "created" and not CREATION_TIME_RELIABLE:
                self.log("Note: this system doesn't expose a true 'creation date' for files, so")
                self.log("this will use the closest available stand-in (last metadata change).")

            image_paths = sort_images(images, method)

            self.log(f"Found {len(image_paths)} image(s), in this order:")
            for p in image_paths:
                self.log(f"  - {p.name}")

            loaded = [img for img in (load_image(p, self.log) for p in image_paths) if img is not None]
            if not loaded:
                self.log("None of the matching files could actually be opened as images.")
                return

            output_path = unique_output_path(folder)
            loaded[0].save(output_path, save_all=True, append_images=loaded[1:])
            self.log(f"\nDone! PDF saved to: {output_path}")
        finally:
            self.msg_queue.put(None)  # always tell the main thread we're done


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
