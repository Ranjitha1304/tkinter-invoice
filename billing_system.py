
import os
import sys
import sqlite3
import json
import csv
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from tkinter import (
    Tk, Frame, Label, Entry, Button, Listbox, END, StringVar, OptionMenu, Scrollbar,
    messagebox, Toplevel, ttk, filedialog
)
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib import utils
from PIL import Image

# ---------------------------
# Utility helpers
# ---------------------------
def D(x):
    # Decimal with 2 decimal places, rounding half up
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def ensure_dir(path):
    if not os.path.exists(path):
        os.makedirs(path)

# ---------------------------
# Database setup
# ---------------------------
DB_FILE = "billing.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    # invoices table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT UNIQUE,
            date TEXT,
            customer_name TEXT,
            customer_phone TEXT,
            customer_address TEXT,
            subtotal TEXT,
            total_tax TEXT,
            total_amount TEXT,
            items_json TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ---------------------------
# PDF generation
# ---------------------------
PDF_DIR = "invoices_pdf"
ensure_dir(PDF_DIR)

def generate_invoice_pdf(invoice):
    """
    invoice: dict with keys:
      invoice_no, date, customer_name, customer_phone, customer_address,
      subtotal (Decimal), total_tax (Decimal), total_amount (Decimal),
      items: list of dicts {name, qty, unit_price, gst_rate, taxable_value, cgst, sgst, line_total}
    Returns: filepath
    """
    filename = f"Invoice_{invoice['invoice_no']}.pdf"
    filepath = os.path.join(PDF_DIR, filename)
    c = canvas.Canvas(filepath, pagesize=A4)
    width, height = A4

    # Optional: Add a logo if exists
    logo_path = "logo.png"  # if user has a logo file
    if os.path.exists(logo_path):
        try:
            img = utils.ImageReader(logo_path)
            iw, ih = img.getSize()
            aspect = ih / float(iw)
            w = 50 * mm
            h = w * aspect
            c.drawImage(logo_path, 20 * mm, height - 40 * mm, width=w, height=h)
        except Exception:
            pass

    # Company header
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, height - 30 * mm, "Retail Shop")
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, height - 34 * mm, "Temple Street, Chennai")
    c.drawString(20 * mm, height - 38 * mm, "Phone: 9987445412 | GSTIN: 12ABCDE3456F1Z7")

    # Invoice meta
    c.setFont("Helvetica-Bold", 12)
    c.drawString(140 * mm, height - 30 * mm, f"Invoice No: {invoice['invoice_no']}")
    c.setFont("Helvetica", 10)
    c.drawString(140 * mm, height - 34 * mm, f"Date: {invoice['date']}")

    # Customer details box
    c.rect(20 * mm, height - 70 * mm, 170 * mm, 25 * mm, stroke=1, fill=0)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(22 * mm, height - 43 * mm, "Bill To:")
    c.setFont("Helvetica", 10)
    c.drawString(22 * mm, height - 51 * mm, invoice.get('customer_name', ''))
    c.drawString(22 * mm, height - 56 * mm, invoice.get('customer_phone', ''))
    # address might be long -> wrap if needed
    addr = invoice.get('customer_address', '')
    c.drawString(22 * mm, height - 61 * mm, addr[:80])

    # Table header
    table_top = height - 95 * mm
    x_positions = {
        'sno': 22 * mm,
        'desc': 30 * mm,
        'qty': 110 * mm,
        'rate': 125 * mm,
        'taxable': 145 * mm,
        'gst': 165 * mm,
        'total': 185 * mm
    }

    c.setFont("Helvetica-Bold", 9)
    c.drawString(x_positions['sno'], table_top, "S.No")
    c.drawString(x_positions['desc'], table_top, "Description")
    c.drawString(x_positions['qty'], table_top, "Qty")
    c.drawString(x_positions['rate'], table_top, "Rate")
    c.drawString(x_positions['taxable'], table_top, "Taxable")
    c.drawString(x_positions['gst'], table_top, "GST")
    c.drawString(x_positions['total'], table_top, "Total")

    # Table rows
    y = table_top - 8 * mm
    c.setFont("Helvetica", 9)
    for idx, item in enumerate(invoice['items'], start=1):
        if y < 30 * mm:
            c.showPage()
            y = height - 30 * mm
        c.drawString(x_positions['sno'], y, str(idx))
        c.drawString(x_positions['desc'], y, item['name'][:40])
        c.drawRightString(x_positions['qty'] + 8 * mm, y, str(item['qty']))
        c.drawRightString(x_positions['rate'] + 8 * mm, y, f"{D(item['unit_price']):.2f}")
        c.drawRightString(x_positions['taxable'] + 14 * mm, y, f"{D(item['taxable_value']):.2f}")
        c.drawRightString(x_positions['gst'] + 14 * mm, y, f"{item['gst_rate']}%")
        c.drawRightString(x_positions['total'] + 14 * mm, y, f"{D(item['line_total']):.2f}")
        y -= 6 * mm

    # Totals box
    if y < 60 * mm:
        c.showPage()
        y = height - 30 * mm
    totals_top = y - 6 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(170 * mm, totals_top, "Subtotal:")
    c.drawRightString(200 * mm, totals_top, f"{D(invoice['subtotal']):.2f}")

    c.drawRightString(170 * mm, totals_top - 8 * mm, "Total Tax:")
    c.drawRightString(200 * mm, totals_top - 8 * mm, f"{D(invoice['total_tax']):.2f}")

    c.drawRightString(170 * mm, totals_top - 16 * mm, "Total Amount:")
    c.drawRightString(200 * mm, totals_top - 16 * mm, f"{D(invoice['total_amount']):.2f}")

    # GST breakup (CGST/SGST totals)
    cgst_total = sum(D(it.get('cgst', 0)) for it in invoice['items'])
    sgst_total = sum(D(it.get('sgst', 0)) for it in invoice['items'])
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, totals_top - 30 * mm, f"CGST Total: {cgst_total:.2f}")
    c.drawString(20 * mm, totals_top - 36 * mm, f"SGST Total: {sgst_total:.2f}")

    # Footer note
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(20 * mm, 15 * mm, "This is a computer generated invoice. Thank you for your business!")

    c.save()
    return filepath

def print_pdf(filepath):
    """Try to send PDF to default printer. Works on Windows, macOS, Linux (if lp installed)."""
    try:
        if sys.platform.startswith("win"):
            # Windows printing: use os.startfile with "print"
            os.startfile(os.path.abspath(filepath), "print")
            return True
        elif sys.platform == "darwin":
            # macOS
            os.system(f'lpr "{filepath}"')
            return True
        else:
            # Linux/Unix
            os.system(f'lpr "{filepath}"')
            return True
    except Exception as e:
        print("Print error:", e)
        return False

# ---------------------------
# Database operations
# ---------------------------
def save_invoice_to_db(inv):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO invoices (invoice_no, date, customer_name, customer_phone, customer_address, subtotal, total_tax, total_amount, items_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        inv['invoice_no'],
        inv['date'],
        inv['customer_name'],
        inv['customer_phone'],
        inv['customer_address'],
        str(D(inv['subtotal'])),
        str(D(inv['total_tax'])),
        str(D(inv['total_amount'])),
        json.dumps(inv['items'])
    ))
    conn.commit()
    conn.close()

def query_invoices_between(start_date, end_date):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("""
        SELECT invoice_no, date, customer_name, subtotal, total_tax, total_amount, items_json
        FROM invoices
        WHERE date BETWEEN ? AND ?
        ORDER BY date ASC
    """, (start_date, end_date))
    rows = cur.fetchall()
    conn.close()
    results = []
    for r in rows:
        results.append({
            'invoice_no': r[0],
            'date': r[1],
            'customer_name': r[2],
            'subtotal': Decimal(r[3]),
            'total_tax': Decimal(r[4]),
            'total_amount': Decimal(r[5]),
            'items': json.loads(r[6])
        })
    return results

# ---------------------------
# Tkinter UI
# ---------------------------
class BillingApp:
    def __init__(self, root):
        self.root = root
        root.title("Billing & Invoice Management System")
        root.geometry("980x640")

        # Invoice working data
        self.current_items = []  # list of dicts
        self.invoice_counter = self.get_next_invoice_number()

        # Top: customer details frame
        self.build_customer_frame()

        # Middle: items entry & list
        self.build_items_frame()

        # Right: invoice summary & actions
        self.build_summary_frame()

        # Bottom: reports
        self.build_reports_frame()

    def get_next_invoice_number(self):
        # Generate invoice number as YYYYMMDDNNN or incremental if present
        today = date.today().strftime("%Y%m%d")
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT invoice_no FROM invoices WHERE invoice_no LIKE ? ORDER BY invoice_no DESC LIMIT 1", (f"{today}%",))
        r = cur.fetchone()
        conn.close()
        if r:
            last = r[0]
            seq = int(last[-3:]) + 1
        else:
            seq = 1
        return f"{today}{seq:03d}"

    def build_customer_frame(self):
        frame = Frame(self.root, padx=8, pady=8)
        frame.place(x=10, y=10, width=740, height=110)

        Label(frame, text="Customer Name").grid(row=0, column=0, sticky='w')
        self.cust_name = Entry(frame, width=30)
        self.cust_name.grid(row=0, column=1, padx=6, pady=2)

        Label(frame, text="Phone").grid(row=0, column=2, sticky='w')
        self.cust_phone = Entry(frame, width=20)
        self.cust_phone.grid(row=0, column=3, padx=6, pady=2)

        Label(frame, text="Address").grid(row=1, column=0, sticky='w')
        self.cust_addr = Entry(frame, width=70)
        self.cust_addr.grid(row=1, column=1, columnspan=3, padx=6, pady=2)

        Label(frame, text=f"Invoice No: {self.invoice_counter}", font=('Helvetica', 10, 'bold')).grid(row=0, column=4, padx=10)
        Label(frame, text=f"Date: {datetime.now().strftime('%Y-%m-%d')}", font=('Helvetica', 10)).grid(row=1, column=4, padx=10)

    def build_items_frame(self):
        frame = Frame(self.root, padx=8, pady=8, relief='groove', bd=1)
        frame.place(x=10, y=130, width=740, height=360)

        Label(frame, text="Item Description").grid(row=0, column=0, sticky='w')
        self.item_name = Entry(frame, width=40)
        self.item_name.grid(row=0, column=1, padx=6, pady=2)

        Label(frame, text="Qty").grid(row=1, column=0, sticky='w')
        self.item_qty = Entry(frame, width=8)
        self.item_qty.grid(row=1, column=1, sticky='w', padx=6)

        Label(frame, text="Unit Price").grid(row=1, column=1, sticky='e')
        self.item_price = Entry(frame, width=12)
        self.item_price.grid(row=1, column=1, sticky='e', padx=76)

        Label(frame, text="GST %").grid(row=1, column=2, sticky='w', padx=10)
        self.gst_var = StringVar(value="18")
        gst_choices = ["0", "5", "12", "18", "28"]
        OptionMenu(frame, self.gst_var, *gst_choices).grid(row=1, column=3, sticky='w')

        Button(frame, text="Add Item", command=self.add_item).grid(row=1, column=4, padx=6)

        # Items list (Listbox with scrollbar)
        self.items_list = ttk.Treeview(frame, columns=('desc','qty','rate','gst','taxable','line_total'), show='headings', height=9)
        for col, title in [('desc','Description'), ('qty','Qty'), ('rate','Rate'), ('gst','GST%'), ('taxable','Taxable'), ('line_total','Total')]:
            self.items_list.heading(col, text=title)
            self.items_list.column(col, width=100, anchor='center')
        self.items_list.column('desc', width=250, anchor='w')
        self.items_list.grid(row=2, column=0, columnspan=6, pady=10, padx=6)

        # Buttons under list
        Button(frame, text="Remove Selected", command=self.remove_selected).grid(row=3, column=0, pady=6)
        Button(frame, text="Clear All", command=self.clear_items).grid(row=3, column=1, pady=6)

    def build_summary_frame(self):
        frame = Frame(self.root, padx=8, pady=8, relief='groove', bd=1)
        frame.place(x=760, y=10, width=200, height=420)

        Label(frame, text="Invoice Summary", font=('Helvetica', 12, 'bold')).pack()

        self.subtotal_var = StringVar(value="0.00")
        self.total_tax_var = StringVar(value="0.00")
        self.total_var = StringVar(value="0.00")

        Label(frame, text="Subtotal:").pack(anchor='w', padx=8, pady=6)
        Label(frame, textvariable=self.subtotal_var, font=('Helvetica', 10, 'bold')).pack(anchor='w', padx=8)

        Label(frame, text="Total Tax:").pack(anchor='w', padx=8, pady=6)
        Label(frame, textvariable=self.total_tax_var, font=('Helvetica', 10, 'bold')).pack(anchor='w', padx=8)

        Label(frame, text="Total Amount:").pack(anchor='w', padx=8, pady=6)
        Label(frame, textvariable=self.total_var, font=('Helvetica', 12, 'bold')).pack(anchor='w', padx=8)

        Button(frame, text="Save Invoice", command=self.save_invoice, width=20).pack(pady=8)
        Button(frame, text="Generate PDF", command=self.generate_pdf_current_invoice, width=20).pack(pady=4)
        Button(frame, text="Save & Print", command=self.save_pdf_and_print, width=20).pack(pady=4)

    def build_reports_frame(self):
        frame = Frame(self.root, padx=8, pady=8)
        frame.place(x=10, y=500, width=940, height=130)

        Label(frame, text="Reports", font=('Helvetica', 12, 'bold')).grid(row=0, column=0, sticky='w')

        Label(frame, text="From (YYYY-MM-DD)").grid(row=1, column=0, sticky='w')
        self.report_from = Entry(frame, width=16)
        self.report_from.grid(row=1, column=1, padx=6)
        Label(frame, text="To (YYYY-MM-DD)").grid(row=1, column=2, sticky='w')
        self.report_to = Entry(frame, width=16)
        self.report_to.grid(row=1, column=3, padx=6)

        Button(frame, text="Load Report", command=self.load_report).grid(row=1, column=4, padx=6)
        Button(frame, text="Export CSV", command=self.export_report_csv).grid(row=1, column=5, padx=6)
        Button(frame, text="Export PDF", command=self.export_report_pdf).grid(row=1, column=6, padx=6)

        # Treeview to show invoices in range
        self.report_view = ttk.Treeview(frame, columns=('inv','date','cust','amount'), show='headings', height=4)
        for col, title in [('inv','Invoice'), ('date','Date'), ('cust','Customer'), ('amount','Amount')]:
            self.report_view.heading(col, text=title)
            self.report_view.column(col, width=200)
        self.report_view.grid(row=2, column=0, columnspan=8, pady=8)

    # ----------------- item actions -----------------
    def add_item(self):
        name = self.item_name.get().strip()
        qty_text = self.item_qty.get().strip()
        price_text = self.item_price.get().strip()
        gst_text = self.gst_var.get().strip()

        if not name or not qty_text or not price_text:
            messagebox.showwarning("Missing data", "Please provide item name, qty and price.")
            return
        try:
            qty = D(qty_text)
            price = D(price_text)
        except Exception:
            messagebox.showerror("Invalid number", "Please enter valid numeric values for qty and price.")
            return

        gst_rate = Decimal(gst_text)
        taxable_value = (qty * price).quantize(Decimal("0.01"))
        tax_amount = (taxable_value * gst_rate / Decimal(100)).quantize(Decimal("0.01"))
        # split CGST & SGST equally (assuming intra-state)
        cgst = (tax_amount / 2).quantize(Decimal("0.01"))
        sgst = (tax_amount - cgst).quantize(Decimal("0.01"))
        line_total = (taxable_value + tax_amount).quantize(Decimal("0.01"))

        item = {
            'name': name,
            'qty': float(qty),
            'unit_price': float(price),
            'gst_rate': int(gst_rate),
            'taxable_value': float(taxable_value),
            'cgst': float(cgst),
            'sgst': float(sgst),
            'tax_amount': float(tax_amount),
            'line_total': float(line_total)
        }
        self.current_items.append(item)
        self.refresh_items_list()
        self.item_name.delete(0, END)
        self.item_qty.delete(0, END)
        self.item_price.delete(0, END)

    def refresh_items_list(self):
        for i in self.items_list.get_children():
            self.items_list.delete(i)
        subtotal = D(0)
        total_tax = D(0)
        total_amount = D(0)
        for it in self.current_items:
            self.items_list.insert('', END, values=(
                it['name'], it['qty'], f"{D(it['unit_price']):.2f}", f"{it['gst_rate']}", f"{D(it['taxable_value']):.2f}", f"{D(it['line_total']):.2f}"
            ))
            subtotal += D(it['taxable_value'])
            total_tax += D(it['tax_amount'])
            total_amount += D(it['line_total'])
        self.subtotal_var.set(f"{subtotal:.2f}")
        self.total_tax_var.set(f"{total_tax:.2f}")
        self.total_var.set(f"{total_amount:.2f}")

    def remove_selected(self):
        selected = self.items_list.selection()
        if not selected:
            messagebox.showinfo("Select", "Please select an item to remove.")
            return
        idx = self.items_list.index(selected[0])
        del self.current_items[idx]
        self.refresh_items_list()

    def clear_items(self):
        if messagebox.askyesno("Clear", "Clear all items?"):
            self.current_items.clear()
            self.refresh_items_list()

    # ----------------- invoice actions -----------------
    def collect_invoice_data(self):
        if not self.current_items:
            messagebox.showwarning("No items", "Add at least one item before saving.")
            return None
        inv = {}
        inv['invoice_no'] = self.invoice_counter
        inv['date'] = datetime.now().strftime("%Y-%m-%d")
        inv['customer_name'] = self.cust_name.get().strip()
        inv['customer_phone'] = self.cust_phone.get().strip()
        inv['customer_address'] = self.cust_addr.get().strip()
        inv['items'] = self.current_items.copy()
        inv['subtotal'] = sum(D(it['taxable_value']) for it in inv['items'])
        inv['total_tax'] = sum(D(it['tax_amount']) for it in inv['items'])
        inv['total_amount'] = sum(D(it['line_total']) for it in inv['items'])
        return inv

    def save_invoice(self):
        inv = self.collect_invoice_data()
        if not inv:
            return
        try:
            save_invoice_to_db(inv)
            messagebox.showinfo("Saved", f"Invoice {inv['invoice_no']} saved.")
            # reset for next invoice
            self.current_items.clear()
            self.refresh_items_list()
            self.invoice_counter = self.get_next_invoice_number()
            self.cust_name.delete(0, END)
            self.cust_phone.delete(0, END)
            self.cust_addr.delete(0, END)
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", "Invoice number conflict. Try again.")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def generate_pdf_current_invoice(self):
        inv = self.collect_invoice_data()
        if not inv:
            return
        pdf_path = generate_invoice_pdf(inv)
        messagebox.showinfo("PDF Generated", f"PDF generated at:\n{pdf_path}")
        # open the PDF using default viewer
        try:
            if sys.platform.startswith("win"):
                os.startfile(pdf_path)
            elif sys.platform == "darwin":
                os.system(f'open "{pdf_path}"')
            else:
                os.system(f'xdg-open "{pdf_path}"')
        except Exception:
            pass

    def save_pdf_and_print(self):
        inv = self.collect_invoice_data()
        if not inv:
            return
        try:
            save_invoice_to_db(inv)
        except Exception:
            pass
        pdf_path = generate_invoice_pdf(inv)
        ok = messagebox.askyesno("Print", "Do you want to send invoice to printer now?")
        if ok:
            success = print_pdf(pdf_path)
            if success:
                messagebox.showinfo("Printing", "Sent to printer (may take a moment).")
            else:
                messagebox.showwarning("Printing Failed", "Could not print automatically. Open the PDF manually to print.")
        # reset
        self.current_items.clear()
        self.refresh_items_list()
        self.invoice_counter = self.get_next_invoice_number()
        self.cust_name.delete(0, END)
        self.cust_phone.delete(0, END)
        self.cust_addr.delete(0, END)

    # ----------------- reports -----------------
    def load_report(self):
        start = self.report_from.get().strip()
        end = self.report_to.get().strip()
        if not start or not end:
            messagebox.showwarning("Dates needed", "Please enter From and To dates in YYYY-MM-DD format.")
            return
        try:
            # validate
            datetime.strptime(start, "%Y-%m-%d")
            datetime.strptime(end, "%Y-%m-%d")
        except Exception:
            messagebox.showerror("Invalid date", "Please use YYYY-MM-DD format.")
            return
        invoices = query_invoices_between(start, end)
        for i in self.report_view.get_children():
            self.report_view.delete(i)
        for inv in invoices:
            self.report_view.insert('', END, values=(inv['invoice_no'], inv['date'], inv['customer_name'], f"{D(inv['total_amount']):.2f}"))
        # show summary in a popup
        total_amount = sum(inv['total_amount'] for inv in invoices)
        total_tax = sum(inv['total_tax'] for inv in invoices)
        total_sub = sum(inv['subtotal'] for inv in invoices)
        messagebox.showinfo("Report Loaded", f"Invoices: {len(invoices)}\nSubtotal total: {D(total_sub):.2f}\nTax total: {D(total_tax):.2f}\nNet sales: {D(total_amount):.2f}")

    def export_report_csv(self):
        start = self.report_from.get().strip()
        end = self.report_to.get().strip()
        if not start or not end:
            messagebox.showwarning("Dates needed", "Please enter From and To dates in YYYY-MM-DD format.")
            return
        invoices = query_invoices_between(start, end)
        if not invoices:
            messagebox.showinfo("No data", "No invoices in this date range.")
            return
        filepath = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files","*.csv")], initialfile=f"report_{start}_to_{end}.csv")
        if not filepath:
            return
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["Invoice No", "Date", "Customer", "Subtotal", "Total Tax", "Total Amount"])
            for inv in invoices:
                writer.writerow([inv['invoice_no'], inv['date'], inv['customer_name'], f"{D(inv['subtotal']):.2f}", f"{D(inv['total_tax']):.2f}", f"{D(inv['total_amount']):.2f}"])
        messagebox.showinfo("Exported", f"Report exported to {filepath}")

    def export_report_pdf(self):
        start = self.report_from.get().strip()
        end = self.report_to.get().strip()
        if not start or not end:
            messagebox.showwarning("Dates needed", "Please enter From and To dates in YYYY-MM-DD format.")
            return
        invoices = query_invoices_between(start, end)
        if not invoices:
            messagebox.showinfo("No data", "No invoices in this date range.")
            return
        pdf_path = os.path.join(PDF_DIR, f"Report_{start}_to_{end}.pdf")
        c = canvas.Canvas(pdf_path, pagesize=A4)
        width, height = A4
        c.setFont("Helvetica-Bold", 14)
        c.drawString(20 * mm, height - 20 * mm, f"Sales Report: {start} to {end}")
        c.setFont("Helvetica", 10)
        y = height - 30 * mm
        c.drawString(20 * mm, y, "Invoice No")
        c.drawString(60 * mm, y, "Date")
        c.drawString(90 * mm, y, "Customer")
        c.drawString(140 * mm, y, "Amount")
        y -= 8 * mm
        total = D(0)
        for inv in invoices:
            if y < 30 * mm:
                c.showPage()
                y = height - 30 * mm
            c.drawString(20 * mm, y, inv['invoice_no'])
            c.drawString(60 * mm, y, inv['date'])
            c.drawString(90 * mm, y, inv['customer_name'][:30])
            c.drawRightString(200 * mm, y, f"{D(inv['total_amount']):.2f}")
            total += D(inv['total_amount'])
            y -= 6 * mm
        c.setFont("Helvetica-Bold", 11)
        c.drawString(20 * mm, y - 6 * mm, f"Total Sales: {D(total):.2f}")
        c.save()
        messagebox.showinfo("Report PDF", f"Report exported to {pdf_path}")
        try:
            if sys.platform.startswith("win"):
                os.startfile(pdf_path)
            elif sys.platform == "darwin":
                os.system(f'open "{pdf_path}"')
            else:
                os.system(f'xdg-open "{pdf_path}"')
        except Exception:
            pass

# ---------------------------
# Run the app
# ---------------------------
if __name__ == "__main__":
    root = Tk()
    app = BillingApp(root)
    root.mainloop()
