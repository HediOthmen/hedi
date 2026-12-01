import sqlite3
import threading
import re
from datetime import datetime

import cv2
from rapidocr_onnxruntime import RapidOCR
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk 


DB_NAME = "parking.db"
CAPACITY = 30


db = sqlite3.connect(DB_NAME, check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS pointages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plaque TEXT NOT NULL,
    entree TEXT NOT NULL,
    sortie TEXT,
    duree INTEGER,
    statut TEXT NOT NULL
)
""")
db.commit()


class ParkingApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Parking Intelligent")
        self.root.geometry("1150x700")

        self.camera = None
        self.running = False
        self.camera_action = "ENTREE"
        self.frame_entree = None
        self.frame_sortie = None

        # RapidOCR est chargé une seule fois au démarrage.
        self.reader = RapidOCR()

        self.create_interface()
        self.refresh_summary()
        self.refresh_history()

    def create_interface(self):
        sidebar = tk.Frame(self.root, bg="#243447", width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text="PARKING", bg="#243447", fg="#67B7FF",
                 font=("Segoe UI", 18, "bold")).pack(pady=(25, 35))

        tk.Button(sidebar, text="Caméra Entrée", command=lambda: self.open_camera("ENTREE"),
                  bg="#34495E", fg="white", relief="flat", width=18, height=2).pack(pady=7)
        tk.Button(sidebar, text="Caméra Sortie", command=lambda: self.open_camera("SORTIE"),
                  bg="#34495E", fg="white", relief="flat", width=18, height=2).pack(pady=7)
        tk.Button(sidebar, text="Quitter", command=self.close,
                  bg="#C0392B", fg="white", relief="flat", width=18).pack(side="bottom", pady=25)

        main = tk.Frame(self.root, bg="#EEF2F6")
        main.pack(side="left", fill="both", expand=True, padx=20, pady=15)

        tk.Label(main, text="Gestion du Parking Intelligent", bg="#EEF2F6",
                 fg="#263746", font=("Segoe UI", 17, "bold")).pack(anchor="w")

        summary = tk.LabelFrame(main, text="Résumé du Parking", bg="white", padx=15, pady=10)
        summary.pack(fill="x", pady=(12, 8))

        self.summary_label = tk.Label(summary, text="0 / 30 places utilisées", bg="white",
                                      font=("Segoe UI", 11, "bold"))
        self.summary_label.pack(side="left", padx=10)
        self.progress = ttk.Progressbar(summary, maximum=CAPACITY, length=600)
        self.progress.pack(side="left", padx=15)

        camera_frame = tk.LabelFrame(main, text="Caméra", bg="white", padx=8, pady=8)
        camera_frame.pack(fill="both", expand=True)

        self.video_label = tk.Label(camera_frame, text="Ouvrez une caméra",
                                    bg="#20262D", fg="white")
        self.video_label.pack(fill="both", expand=True)

        buttons = tk.Frame(camera_frame, bg="white")
        buttons.pack(fill="x", pady=6)

        tk.Button(buttons, text="Importer une image", command=self.import_image,
                  relief="flat").pack(side="right", padx=4)
        tk.Button(buttons, text="Arrêter", command=self.stop_camera,
                  relief="flat").pack(side="right", padx=4)
        tk.Button(buttons, text="Lire la plaque", command=self.capture_read,
                  bg="#67B7FF", relief="flat").pack(side="right", padx=4)

        self.action = tk.StringVar(value="ENTREE")
        tk.Radiobutton(buttons, text="Entrée", variable=self.action,
                       value="ENTREE", bg="white").pack(side="left", padx=5)
        tk.Radiobutton(buttons, text="Sortie", variable=self.action,
                       value="SORTIE", bg="white").pack(side="left", padx=5)

        plaque_row = tk.Frame(main, bg="#EEF2F6")
        plaque_row.pack(fill="x", pady=7)
        tk.Label(plaque_row, text="Plaque détectée:", bg="#EEF2F6").pack(side="left")
        self.plate_entry = tk.Entry(plaque_row, width=20, font=("Segoe UI", 12, "bold"))
        self.plate_entry.pack(side="left", padx=8)
        tk.Button(plaque_row, text="Valider le pointage", command=self.validate,
                  bg="#28A745", fg="white", relief="flat").pack(side="left")

        history = tk.LabelFrame(main, text="Historique des Pointages", bg="white", padx=8, pady=8)
        history.pack(fill="x")

        search_row = tk.Frame(history, bg="white")
        search_row.pack(fill="x", pady=(0, 6))
        tk.Label(search_row, text="Rechercher:", bg="white").pack(side="left")
        self.search_entry = tk.Entry(search_row)
        self.search_entry.pack(side="left", padx=5)
        tk.Button(search_row, text="OK", command=self.search_history,
                  relief="flat").pack(side="left")
        tk.Button(search_row, text="Tout afficher", command=self.refresh_history,
                  relief="flat").pack(side="left", padx=5)

        columns = ("plaque", "entree", "sortie", "duree", "statut")
        self.table = ttk.Treeview(history, columns=columns, show="headings", height=7)
        for column, title, width in (
            ("plaque", "Plaque", 150),
            ("entree", "Entrée", 170),
            ("sortie", "Sortie", 170),
            ("duree", "Durée", 100),
            ("statut", "Statut", 90),
        ):
            self.table.heading(column, text=title)
            self.table.column(column, width=width, anchor="center")
        self.table.pack(fill="x")

    def open_camera(self, action):
        self.action.set(action)
        self.camera_action = action
        self.stop_camera()

        camera_index = 0 if action == "ENTREE" else 1
        self.camera = cv2.VideoCapture(camera_index)
        if not self.camera.isOpened():
            messagebox.showerror("Caméra", "Impossible d’ouvrir la caméra")
            self.camera = None
            return

        self.running = True
        threading.Thread(target=self.camera_loop, daemon=True).start()

    def camera_loop(self):
        while self.running:
            ok, frame = self.camera.read()
            if ok:
                if self.camera_action == "ENTREE":
                    self.frame_entree = frame.copy()
                else:
                    self.frame_sortie = frame.copy()

                shown = frame.copy()
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                contours, _ = cv2.findContours(cv2.Canny(gray, 50, 150), cv2.RETR_LIST,
                                               cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    contour = max(contours, key=cv2.contourArea)
                    x, y, w, h = cv2.boundingRect(contour)
                    if w > frame.shape[1] * 0.25 and h > frame.shape[0] * 0.20:
                        cv2.rectangle(shown, (x, y), (x + w, y + h), (0, 255, 0), 3)
                self.show_image(shown)

    def stop_camera(self):
        self.running = False
        if self.camera:
            self.camera.release()
            self.camera = None

    def import_image(self):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp")])
        if not path:
            return

        frame = cv2.imread(path)
        if frame is None:
            messagebox.showerror("Image", "Impossible de charger l’image")
            return

        if self.action.get() == "ENTREE":
            self.frame_entree = frame
        else:
            self.frame_sortie = frame
        self.show_image(frame)

    def show_image(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        image.thumbnail((760, 360), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(image)
        self.video_label.configure(image=photo, text="")
        self.video_label.image = photo

    def capture_read(self):
        action = self.action.get()
        frame = self.frame_entree if action == "ENTREE" else self.frame_sortie
        if frame is None:
            messagebox.showwarning("Capture", "Ouvrez une caméra ou importez une image")
            return

        plate = self.detect_plate(frame)
        self.plate_entry.delete(0, tk.END)
        self.plate_entry.insert(0, plate)

    def detect_plate(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.bilateralFilter(gray, 11, 17, 17)
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

        h, w = gray.shape
        candidates = []
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:250]:
            x, y, cw, ch = cv2.boundingRect(contour)
            ratio = cw / ch if ch else 0
            area = cv2.contourArea(contour)
            if 2.0 < ratio < 8.0 and area > 500:
                candidates.append((x, y, cw, ch))

        plate_text = ""
        annotated = frame.copy()

        for x, y, cw, ch in candidates:
            roi = frame[max(0, y - 5):min(h, y + ch + 5),
                        max(0, x - 5):min(w, x + cw + 5)]
            if roi.size == 0:
                continue

            roi = cv2.resize(roi, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            results, _ = self.reader(roi)

            if results:
                for _, text, _ in results:
                    cleaned = re.sub(r"[^0-9A-Z]", "", text.upper())
                    if len(cleaned) >= 3 and any(char.isdigit() for char in cleaned):
                        plate_text = cleaned
                        cv2.rectangle(annotated, (x, y), (x + cw, y + ch),
                                      (0, 255, 255), 3)
                        break
            if plate_text:
                break

        self.show_image(annotated)
        return plate_text

    def normalize_plate(self, plate):
        plate = plate.upper().replace(" ", "").replace("-", "")
        return re.sub(r"[^0-9A-Z]", "", plate)

    def validate(self):
        plate = self.normalize_plate(self.plate_entry.get())
        if not plate:
            messagebox.showwarning("Plaque", "Veuillez saisir ou lire une plaque")
            return

        now = datetime.now()

        if self.action.get() == "ENTREE":
            active = db.execute("""
                SELECT id FROM pointages
                WHERE plaque=? AND statut='PARKED'
            """, (plate,)).fetchone()

            occupied = db.execute("""
                SELECT COUNT(*) FROM pointages WHERE statut='PARKED'
            """).fetchone()[0]

            if active:
                messagebox.showwarning("Entrée", "Ce véhicule est déjà dans le parking")
                return
            if occupied >= CAPACITY:
                messagebox.showwarning("Parking", "Le parking est complet")
                return

            db.execute("""
                INSERT INTO pointages (plaque, entree, sortie, duree, statut)
                VALUES (?, ?, NULL, NULL, 'PARKED')
            """, (plate, now.isoformat(timespec="seconds")))
            db.commit()
            messagebox.showinfo("Entrée", f"Entrée enregistrée : {plate}")

        else:
            row = db.execute("""
                SELECT id, entree FROM pointages
                WHERE plaque=? AND statut='PARKED'
                ORDER BY id DESC LIMIT 1
            """, (plate,)).fetchone()

            if not row:
                messagebox.showwarning("Sortie", "Aucune entrée active pour ce véhicule")
                return

            record_id, entry_text = row
            entry = datetime.fromisoformat(entry_text)
            duration = max(0, int((now - entry).total_seconds()))

            db.execute("""
                UPDATE pointages
                SET sortie=?, duree=?, statut='SORTED'
                WHERE id=?
            """, (now.isoformat(timespec="seconds"), duration, record_id))
            db.commit()

            hours, rest = divmod(duration, 3600)
            minutes, seconds = divmod(rest, 60)
            messagebox.showinfo("Sortie", f"Durée : {hours:02d}:{minutes:02d}:{seconds:02d}")

        self.refresh_summary()
        self.refresh_history()

    def refresh_summary(self):
        occupied = db.execute("""
            SELECT COUNT(*) FROM pointages WHERE statut='PARKED'
        """).fetchone()[0]
        self.summary_label.configure(text=f"{occupied} / {CAPACITY} places utilisées")
        self.progress["value"] = occupied

    def refresh_history(self):
        rows = db.execute("""
            SELECT plaque, entree, sortie, duree, statut
            FROM pointages ORDER BY id DESC
        """).fetchall()
        self.show_history(rows)

    def search_history(self):
        search = self.search_entry.get().strip()
        if not search:
            self.refresh_history()
            return

        rows = db.execute("""
            SELECT plaque, entree, sortie, duree, statut
            FROM pointages
            WHERE plaque LIKE ? OR entree LIKE ? OR sortie LIKE ?
            ORDER BY id DESC
        """, (f"%{search}%", f"%{search}%", f"%{search}%")).fetchall()
        self.show_history(rows)

    def show_history(self, rows):
        for item in self.table.get_children():
            self.table.delete(item)

        for plate, entry, exit_time, duration, status in rows:
            if duration is None:
                duration_text = "—"
            else:
                hours, rest = divmod(duration, 3600)
                minutes, seconds = divmod(rest, 60)
                duration_text = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

            self.table.insert("", "end", values=(
                plate,
                entry[:16].replace("T", " "),
                exit_time[:16].replace("T", " ") if exit_time else "—",
                duration_text,
                status,
            ))

    def close(self):
        self.stop_camera()
        db.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = ParkingApp(root)
    root.protocol("WM_DELETE_WINDOW", app.close)
    root.mainloop()
