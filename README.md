# Images Folder to PDF (GUI)

A simple, lightweight desktop application built with Python and Tkinter for working with PDF files and images.

## Features

### 📷 Images → PDF
- Convert all images in a folder into a single PDF.
- Supports:
  - JPG
  - JPEG
  - PNG
  - BMP
  - GIF
  - TIFF
  - WEBP
- Sort images by:
  - File Name (Natural Sort)
  - Modified Date
  - Creation Date
- Automatically fixes image orientation using EXIF data.
- Automatically converts images to RGB.
- Prevents overwriting existing PDFs.

---

### 📄 Merge PDFs
- Merge all PDF files inside a folder into one PDF.
- Sort PDFs by:
  - File Name
  - Modified Date
  - Creation Date
- Skips unreadable or password-protected PDFs.
- Automatically creates a unique output filename.

---

### ✂️ Split PDF
- Split a PDF into:
  - Equal parts
  - Custom page ranges
- Automatically creates an output folder.
- Preserves original PDF.
- Supports encrypted PDF detection.

---

## Technologies Used

- Python 3
- Tkinter
- Pillow
- pypdf
- pathlib
- threading
- queue

---

## Requirements

- Python 3.9 or later

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Installation

Clone the repository:

```bash
git clone [https://github.com/gonekoushik226-gif/Images-to-PDF-GUI.git]
```

Move into the project folder:

```bash
cd Images-to-PDF-GUI
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the application:

```bash
python images_to_pdf_gui.py
```

---

## Project Structure

```
PDF-Toolbox/
│
├── images_to_pdf_gui.py
├── README.md
├── requirements.txt
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
└── .gitignore
```

---

## Screenshots

Add screenshots here after uploading them.

Example:

- Images to PDF
- Merge PDFs
- Split PDF

---

## License

This project is licensed under the MIT License.

---

## Version

Current Version: **v2.0.0**
