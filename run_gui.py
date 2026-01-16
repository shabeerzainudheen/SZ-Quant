"""Launch the QuantDesk GUI application"""
import tkinter as tk
from gui_new import QuantDeskApp

if __name__ == "__main__":
    root = tk.Tk()
    app = QuantDeskApp(root)
    root.mainloop()

