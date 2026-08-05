"""
PDF Toolbox (GUI version)
---------------------------------------------
Three small tools in one window:

  * Images -> PDF   combine a folder of images into a single PDF
  * Merge PDFs      combine a folder of PDFs into a single PDF
  * Split PDF       split one PDF into several PDFs

For "Images -> PDF" and "Merge PDFs": paste a folder path directly, or
click Browse to pick one. Choose the order (name, modified date, or
created date) and go. Non-matching files are ignored automatically.

For "Split PDF": paste the path to a single PDF, or click Browse. The
app checks the file and tells you how many pages it has, then asks
(in a small popup) either how many equal parts you want, or the exact
page ranges to split it into. The parts are saved in a new
"<name>_split" folder next to the original file.

Setup (one-time):
    pip install Pillow pypdf
    (Linux only, if tkinter is missing: sudo apt install python3-tk)

Run:
    python images_to_pdf_gui.py
"""

import re
import sys
import queue
import threading
import tkinter as tk
from tkinter import filedialog, scrolledtext, simpledialog, ttk
from pathlib import Path
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".tif", ".webp"}
PDF_EXTENSIONS = {".pdf"}

# A true "creation time" is only reported by the OS on Windows and macOS.
# On Linux, st_ctime is the last metadata-change time, not creation time --
# it's the closest available stand-in, not a guaranteed creation date.
CREATION_TIME_RELIABLE = sys.platform in ("win32", "darwin")


# --------------------------------------------------------------------------
# Shared helpers (used by more than one tab)
# --------------------------------------------------------------------------

def find_files(folder: Path, extensions):
    """Return files in the folder (unsorted) whose suffix is in extensions."""
    return [
        f for f in folder.iterdir()
        if f.is_file() and f.suffix.lower() in extensions
    ]


def find_images(folder: Path):
    return find_files(folder, IMAGE_EXTENSIONS)


def find_pdfs(folder: Path):
    return find_files(folder, PDF_EXTENSIONS)


def natural_name_key(path: Path):
    """Name sort that treats digit runs as numbers, so img2 comes before img10."""
    return [int(chunk) if chunk.isdigit() else chunk.lower()
            for chunk in re.split(r"(\d+)", path.name)]


def get_creation_time(path: Path) -> float:
    stat = path.stat()
    return getattr(stat, "st_birthtime", stat.st_ctime)


def sort_paths(paths, method: str):
    if method == "name":
        return sorted(paths, key=natural_name_key)
    if method == "modified":
        return sorted(paths, key=lambda f: f.stat().st_mtime)
    if method == "created":
        return sorted(paths, key=get_creation_time)
    raise ValueError(f"Unknown sort method: {method}")


def unique_path(folder: Path, name: str) -> Path:
    """Avoid overwriting an existing file by adding a number before the
    extension if needed (e.g. Merged.pdf -> Merged_1.pdf -> Merged_2.pdf)."""
    candidate = folder / name
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


# --------------------------------------------------------------------------
# Images -> PDF helpers
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# PDF split/merge helpers
# --------------------------------------------------------------------------

def open_pdf(pdf_path: Path):
    """Open a PDF, transparently trying a blank password if it's encrypted
    with one (common for PDFs that are just export-protected).

    Note: pypdf's reader.is_encrypted stays True even after a successful
    decrypt (it reflects whether the file has encryption applied, not
    whether we currently have access) -- so success/failure has to be
    read from decrypt()'s return value, not is_encrypted after the fact.

    Returns (reader, still_locked). still_locked is True only if the file
    is encrypted AND a blank password wasn't enough to open it."""
    reader = PdfReader(str(pdf_path))
    still_locked = False
    if reader.is_encrypted:
        still_locked = not reader.decrypt("")
    return reader, still_locked


def compute_equal_ranges(total_pages: int, num_parts: int):
    """Divide total_pages into num_parts chunks that are as equal as
    possible (sizes differ by at most one page). Returns a list of
    (start, end) tuples, 1-indexed and inclusive."""
    base, remainder = divmod(total_pages, num_parts)
    ranges = []
    page = 1
    for i in range(num_parts):
        size = base + (1 if i < remainder else 0)
        ranges.append((page, page + size - 1))
        page += size
    return ranges


def parse_ranges(range_str: str, total_pages: int):
    """Parse a comma-separated string of page ranges, e.g.
    '1-10, 11-25, 26-end' or '1-5, 8, 10-12', into a list of
    (start, end) tuples, 1-indexed and inclusive. Raises ValueError
    with a human-readable message if anything looks invalid."""
    ranges = []
    for chunk in range_str.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_s, _, end_s = chunk.partition("-")
            start_s, end_s = start_s.strip(), end_s.strip()
            if end_s.lower() == "end":
                end_s = str(total_pages)
            if not start_s.isdigit() or not end_s.isdigit():
                raise ValueError(f"'{chunk}' isn't a valid range")
            start, end = int(start_s), int(end_s)
        else:
            if not chunk.isdigit():
                raise ValueError(f"'{chunk}' isn't a valid page number")
            start = end = int(chunk)
        if start < 1 or end > total_pages or start > end:
            raise ValueError(f"'{chunk}' is outside 1-{total_pages}")
        ranges.append((start, end))
    if not ranges:
        raise ValueError("no ranges given")
    return ranges


def split_pdf(pdf_path: Path, ranges, log):
    """Split pdf_path into one file per (start, end) page range (1-indexed,
    inclusive). Output files go in a new '<name>_split' folder next to the
    source PDF. Returns that output folder."""
    reader, still_locked = open_pdf(pdf_path)
    if still_locked:
        raise ValueError("PDF is password-protected")
    out_dir = pdf_path.parent / f"{pdf_path.stem}_split"
    out_dir.mkdir(exist_ok=True)
    for start, end in ranges:
        writer = PdfWriter()
        for i in range(start - 1, end):
            writer.add_page(reader.pages[i])
        label = f"p{start}" if start == end else f"p{start}-{end}"
        out_path = unique_path(out_dir, f"{pdf_path.stem}_{label}.pdf")
        with open(out_path, "wb") as f:
            writer.write(f)
        log(f"  Saved pages {start}-{end} -> {out_path.name}")
    return out_dir


def merge_pdfs(pdf_paths, output_path: Path, log) -> int:
    """Merge pdf_paths (in the given order) into a single file at
    output_path. Unreadable or still-encrypted files are skipped with a
    log message rather than aborting the whole merge. Returns the total
    number of pages written."""
    writer = PdfWriter()
    total_pages = 0
    for p in pdf_paths:
        try:
            reader, still_locked = open_pdf(p)
            if still_locked:
                log(f"  Skipping '{p.name}' -- it's password-protected.")
                continue
            for page in reader.pages:
                writer.add_page(page)
            total_pages += len(reader.pages)
        except Exception as e:
            log(f"  Skipping '{p.name}' -- couldn't read it as a PDF ({e})")
    if total_pages:
        with open(output_path, "wb") as f:
            writer.write(f)
    return total_pages


class App:
    def __init__(self, root):
        self.root = root
        root.title("PDF Toolbox")
        root.geometry("640x640")
        root.minsize(560, 560)

        notebook = ttk.Notebook(root)
        notebook.pack(fill="x", padx=10, pady=(10, 0))

        images_tab = tk.Frame(notebook)
        merge_tab = tk.Frame(notebook)
        split_tab = tk.Frame(notebook)
        notebook.add(images_tab, text="Images -> PDF")
        notebook.add(merge_tab, text="Merge PDFs")
        notebook.add(split_tab, text="Split PDF")

        self._build_images_tab(images_tab)
        self._build_merge_tab(merge_tab)
        self._build_split_tab(split_tab)

        # All three tabs share one action-button group (only one job runs
        # at a time) and one log/output area below the tabs.
        self.action_buttons = [self.create_btn, self.merge_btn, self.split_btn]

        tk.Label(root, text="Status:").pack(anchor="w", padx=10, pady=(10, 0))
        self.log_box = scrolledtext.ScrolledText(root, height=14, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Tkinter widgets may only be touched from the main thread. Every
        # background job runs on its own thread so the window doesn't
        # freeze; it only ever pushes onto this queue. poll_queue (run via
        # root.after, i.e. on the main thread) is what actually updates
        # the widgets.
        self.msg_queue = queue.Queue()
        self.root.after(100, self.poll_queue)

    # ---- tab layout ----------------------------------------------------

    def _build_images_tab(self, tab):
        pad = {"padx": 10, "pady": 6}
        tk.Label(tab, text="Folder path:").pack(anchor="w", **pad)

        path_frame = tk.Frame(tab)
        path_frame.pack(fill="x", padx=10)
        self.path_var = tk.StringVar()
        tk.Entry(path_frame, textvariable=self.path_var).pack(side="left", fill="x", expand=True, ipady=3)
        tk.Button(path_frame, text="Browse...", command=self.browse_images_folder).pack(side="left", padx=(6, 0))

        tk.Label(tab, text="Sort by:").pack(anchor="w", **pad)
        sort_frame = tk.Frame(tab)
        sort_frame.pack(anchor="w", padx=10)
        self.sort_var = tk.StringVar(value="modified")
        tk.Radiobutton(sort_frame, text="Name", variable=self.sort_var, value="name").pack(side="left")
        tk.Radiobutton(sort_frame, text="Modified date/time", variable=self.sort_var, value="modified").pack(side="left")
        tk.Radiobutton(sort_frame, text="Created date/time", variable=self.sort_var, value="created").pack(side="left")

        self.create_btn = tk.Button(tab, text="Create PDF", command=self.start_conversion)
        self.create_btn.pack(pady=10)

    def _build_merge_tab(self, tab):
        pad = {"padx": 10, "pady": 6}
        tk.Label(tab, text="Folder path (containing the PDFs to merge):").pack(anchor="w", **pad)

        path_frame = tk.Frame(tab)
        path_frame.pack(fill="x", padx=10)
        self.merge_path_var = tk.StringVar()
        tk.Entry(path_frame, textvariable=self.merge_path_var).pack(side="left", fill="x", expand=True, ipady=3)
        tk.Button(path_frame, text="Browse...", command=self.browse_merge_folder).pack(side="left", padx=(6, 0))

        tk.Label(tab, text="Merge order:").pack(anchor="w", **pad)
        sort_frame = tk.Frame(tab)
        sort_frame.pack(anchor="w", padx=10)
        self.merge_sort_var = tk.StringVar(value="name")
        tk.Radiobutton(sort_frame, text="Name", variable=self.merge_sort_var, value="name").pack(side="left")
        tk.Radiobutton(sort_frame, text="Modified date/time", variable=self.merge_sort_var, value="modified").pack(side="left")
        tk.Radiobutton(sort_frame, text="Created date/time", variable=self.merge_sort_var, value="created").pack(side="left")

        self.merge_btn = tk.Button(tab, text="Merge PDFs", command=self.start_merge)
        self.merge_btn.pack(pady=10)

        tk.Label(
            tab,
            text="Tip: if you re-run this in the same folder, any PDF this tool\n"
                 "already produced here will also get picked up as an input.",
            fg="#777", justify="left",
        ).pack(anchor="w", padx=10)

    def _build_split_tab(self, tab):
        pad = {"padx": 10, "pady": 6}
        tk.Label(tab, text="PDF file to split:").pack(anchor="w", **pad)

        path_frame = tk.Frame(tab)
        path_frame.pack(fill="x", padx=10)
        self.split_path_var = tk.StringVar()
        tk.Entry(path_frame, textvariable=self.split_path_var).pack(side="left", fill="x", expand=True, ipady=3)
        tk.Button(path_frame, text="Browse...", command=self.browse_split_file).pack(side="left", padx=(6, 0))

        self.split_info_var = tk.StringVar(value="")
        tk.Label(tab, textvariable=self.split_info_var, fg="#555").pack(anchor="w", padx=10)

        tk.Label(tab, text="Split by:").pack(anchor="w", **pad)
        mode_frame = tk.Frame(tab)
        mode_frame.pack(anchor="w", padx=10)
        self.split_mode_var = tk.StringVar(value="equal")
        tk.Radiobutton(mode_frame, text="Equal parts", variable=self.split_mode_var, value="equal").pack(side="left")
        tk.Radiobutton(mode_frame, text="Custom page ranges", variable=self.split_mode_var, value="ranges").pack(side="left")

        tk.Label(
            tab, fg="#777", justify="left",
            text="Click Split PDF below -- once the file is checked, you'll be\n"
                 "asked (in a popup) for the part count or the page ranges.",
        ).pack(anchor="w", padx=10, pady=(0, 6))

        self.split_btn = tk.Button(tab, text="Split PDF", command=self.start_split)
        self.split_btn.pack(pady=10)

    # ---- browse handlers -------------------------------------------------

    def browse_images_folder(self):
        folder = filedialog.askdirectory(title="Select folder with images")
        if folder:
            self.path_var.set(folder)

    def browse_merge_folder(self):
        folder = filedialog.askdirectory(title="Select folder with PDFs to merge")
        if folder:
            self.merge_path_var.set(folder)

    def browse_split_file(self):
        file_path = filedialog.askopenfilename(
            title="Select a PDF to split", filetypes=[("PDF files", "*.pdf")]
        )
        if file_path:
            self.split_path_var.set(file_path)

    # ---- logging / queue plumbing ----------------------------------------

    def poll_queue(self):
        try:
            while True:
                item = self.msg_queue.get_nowait()
                if item is None:  # sentinel: a background thread is done
                    for btn in self.action_buttons:
                        btn.config(state="normal")
                else:
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", item + "\n")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)

    def log(self, message):
        """Safe to call from a background thread -- only ever queues text."""
        self.msg_queue.put(message)

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    # ---- Images -> PDF ----------------------------------------------------

    def start_conversion(self):
        raw_path = self.path_var.get().strip().strip('"').strip("'")
        if not raw_path:
            self.log("Please paste a folder path or click Browse first.")
            return
        self.clear_log()
        for btn in self.action_buttons:
            btn.config(state="disabled")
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

            image_paths = sort_paths(images, method)

            self.log(f"Found {len(image_paths)} image(s), in this order:")
            for p in image_paths:
                self.log(f"  - {p.name}")

            loaded = [img for img in (load_image(p, self.log) for p in image_paths) if img is not None]
            if not loaded:
                self.log("None of the matching files could actually be opened as images.")
                return

            output_path = unique_path(folder, "Combined_Images.pdf")
            loaded[0].save(output_path, save_all=True, append_images=loaded[1:])
            self.log(f"\nDone! PDF saved to: {output_path}")
        except Exception as e:
            self.log(f"Something went wrong: {e}")
        finally:
            self.msg_queue.put(None)  # always tell the main thread we're done

    # ---- Merge PDFs ---------------------------------------------------------

    def start_merge(self):
        raw_path = self.merge_path_var.get().strip().strip('"').strip("'")
        if not raw_path:
            self.log("Please paste a folder path or click Browse first.")
            return
        self.clear_log()
        for btn in self.action_buttons:
            btn.config(state="disabled")
        method = self.merge_sort_var.get()
        threading.Thread(target=self.run_merge, args=(raw_path, method), daemon=True).start()

    def run_merge(self, raw_path, method):
        """Runs on a background thread -- must only touch the GUI via self.log()."""
        try:
            folder = Path(raw_path).expanduser()

            if not folder.is_dir():
                self.log(f"'{folder}' is not a valid folder. Check the path and try again.")
                return

            pdfs = find_pdfs(folder)
            if not pdfs:
                self.log("No PDF files found in that folder.")
                return

            if method == "created" and not CREATION_TIME_RELIABLE:
                self.log("Note: this system doesn't expose a true 'creation date' for files, so")
                self.log("this will use the closest available stand-in (last metadata change).")

            pdf_paths = sort_paths(pdfs, method)

            self.log(f"Found {len(pdf_paths)} PDF(s), merging in this order:")
            for p in pdf_paths:
                self.log(f"  - {p.name}")

            output_path = unique_path(folder, "Merged.pdf")
            total_pages = merge_pdfs(pdf_paths, output_path, self.log)
            if not total_pages:
                self.log("None of the matching files could actually be read as PDFs.")
                return

            self.log(f"\nDone! {total_pages} page(s) merged into: {output_path}")
        except Exception as e:
            self.log(f"Something went wrong: {e}")
        finally:
            self.msg_queue.put(None)  # always tell the main thread we're done

    # ---- Split PDF ------------------------------------------------------

    def start_split(self):
        """Runs on the main thread up through the popup dialogs (Tkinter
        dialogs must be created on the main thread); only the actual file
        writing in run_split() happens on a background thread."""
        raw_path = self.split_path_var.get().strip().strip('"').strip("'")
        if not raw_path:
            self.log("Please paste a PDF file path or click Browse first.")
            return
        self.clear_log()

        pdf_path = Path(raw_path).expanduser()
        if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
            self.log(f"'{pdf_path}' is not a valid PDF file. Check the path and try again.")
            return

        try:
            reader, still_locked = open_pdf(pdf_path)
            if still_locked:
                self.log("This PDF is password-protected and can't be read. Remove the password and try again.")
                return
            total_pages = len(reader.pages)
        except Exception as e:
            self.log(f"Couldn't open '{pdf_path.name}' as a PDF ({e}).")
            return

        self.split_info_var.set(f"{pdf_path.name}  --  {total_pages} page(s)")
        self.log(f"'{pdf_path.name}' has {total_pages} page(s).")

        if total_pages < 2:
            self.log("Nothing to split -- a PDF needs at least 2 pages.")
            return

        if self.split_mode_var.get() == "equal":
            parts = simpledialog.askinteger(
                "Split into equal parts",
                f"'{pdf_path.name}' has {total_pages} pages.\nHow many parts do you want?",
                parent=self.root, minvalue=2, maxvalue=total_pages,
            )
            if not parts:
                self.log("Split cancelled.")
                return
            ranges = compute_equal_ranges(total_pages, parts)
            self.log(f"Splitting into {parts} equal part(s)...")
        else:
            ranges = None
            last_input = ""
            prompt = (f"'{pdf_path.name}' has {total_pages} pages.\n"
                      f"Enter comma-separated page ranges, e.g. 1-10, 11-25, 26-{total_pages}:")
            while ranges is None:
                range_str = simpledialog.askstring(
                    "Split by page ranges", prompt, parent=self.root, initialvalue=last_input
                )
                if not range_str:
                    self.log("Split cancelled.")
                    return
                try:
                    ranges = parse_ranges(range_str, total_pages)
                except ValueError as e:
                    self.log(f"'{range_str}' isn't valid -- {e}. Please try again.")
                    last_input = range_str
            self.log(f"Splitting into {len(ranges)} part(s) using custom ranges...")

        for btn in self.action_buttons:
            btn.config(state="disabled")
        threading.Thread(target=self.run_split, args=(pdf_path, ranges), daemon=True).start()

    def run_split(self, pdf_path, ranges):
        """Runs on a background thread -- must only touch the GUI via self.log()."""
        try:
            out_dir = split_pdf(pdf_path, ranges, self.log)
            self.log(f"\nDone! {len(ranges)} file(s) saved in: {out_dir}")
        except Exception as e:
            self.log(f"Something went wrong while splitting: {e}")
        finally:
            self.msg_queue.put(None)  # always tell the main thread we're done


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
