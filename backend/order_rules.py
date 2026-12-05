"""Aturan cetak bersama OrderAPI dan PDFProcessor."""
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PAGES = 200
RATES = {
    ("A4", "BW"): 500,
    ("A4", "Color"): 1500,
    ("F4", "BW"): 600,
    ("F4", "Color"): 1800,
}


def calculate_cost(order):
    rate = RATES[order["paperSize"], order["printType"]]
    return order["pageCount"] * order["copies"] * rate
