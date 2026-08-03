# Images Folder to PDF (GUI)

A simple Python GUI application that combines all images in a selected folder into a single PDF.

## Features
- Browse or paste a folder path
- Sort by filename (natural sort), modified date, or creation date
- Corrects EXIF orientation
- Converts images to RGB automatically
- Avoids overwriting existing PDFs
- Responsive GUI during conversion

## Requirements
- Python 3.9+
- Pillow

Tkinter is included with most Python installations. On many Linux distributions:
```bash
sudo apt install python3-tk
```

## Installation
```bash
git clone <repository-url>
cd <repository>
pip install -r requirements.txt
```

## Run
```bash
python images_to_pdf_gui.py
```

## Output
The generated PDF is saved into the selected image folder as:
- Combined_Images.pdf
- Combined_Images_1.pdf
- Combined_Images_2.pdf
...if previous files already exist.

## License
MIT
