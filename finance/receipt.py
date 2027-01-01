import io

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

MONTHS_PT = {
    1: "janeiro",
    2: "fevereiro",
    3: "março",
    4: "abril",
    5: "maio",
    6: "junho",
    7: "julho",
    8: "agosto",
    9: "setembro",
    10: "outubro",
    11: "novembro",
    12: "dezembro",
}

_UNITS = [
    "",
    "um",
    "dois",
    "três",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
]

_TENS = [
    "",
    "",
    "vinte",
    "trinta",
    "quarenta",
    "cinquenta",
    "sessenta",
    "setenta",
    "oitenta",
    "noventa",
]

_HUNDREDS = [
    "",
    "cento",
    "duzentos",
    "trezentos",
    "quatrocentos",
    "quinhentos",
    "seiscentos",
    "setecentos",
    "oitocentos",
    "novecentos",
]


def _int_to_words(number):
    """Convert integer 0-999999999 to Portuguese words."""
    if number < 0:
        raise ValueError("Number cannot be negative.")
    if number == 0:
        return "zero"

    parts = []
    if number >= 1_000_000:
        millions = number // 1_000_000
        number %= 1_000_000
        if millions == 1:
            parts.append("um milhão")
        else:
            parts.append(f"{_int_to_words(millions)} milhões")

    if number >= 1000:
        thousands = number // 1000
        number %= 1000
        if thousands == 1:
            parts.append("mil")
        else:
            parts.append(f"{_int_to_words(thousands)} mil")

    if number == 100:
        parts.append("cem")
        number = 0
    elif number > 100:
        parts.append(_HUNDREDS[number // 100])
        number %= 100

    if number >= 20:
        parts.append(_TENS[number // 10])
        number %= 10

    if number > 0:
        parts.append(_UNITS[number])

    return " e ".join(parts)


def amount_to_words(amount):
    """Convert a non-negative Decimal amount to Portuguese currency words."""
    if amount < 0:
        raise ValueError("Amount cannot be negative.")

    reais = int(amount)
    centavos = int(round((amount - reais) * 100))

    parts = []
    if reais > 0:
        word = _int_to_words(reais)
        word = word[0].upper() + word[1:]
        if reais >= 1_000_000 and reais % 1_000_000 == 0:
            unit = "de reais"
        else:
            unit = "real" if reais == 1 else "reais"
        parts.append(f"{word} {unit}")

    if centavos > 0:
        word = _int_to_words(centavos)
        if not parts:
            word = word[0].upper() + word[1:]
        parts.append(f'{word} {"centavo" if centavos == 1 else "centavos"}')

    return " e ".join(parts) if parts else "Zero reais"


def format_brl(value):
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _get_org_settings():
    from pages.models import OrganizationSettings

    return OrganizationSettings.load()


def _draw_header(pdf_canvas, center, cursor_y, left_margin, right_margin, org):
    pdf_canvas.setFont("Helvetica-Bold", 13)
    pdf_canvas.drawCentredString(center, cursor_y, org.name.upper())
    cursor_y -= 0.6 * cm

    pdf_canvas.setFont("Helvetica", 9)
    cnpj_parts = []
    if org.cnpj:
        cnpj_parts.append(f"CNPJ: {org.cnpj}")
    if org.pix_key:
        cnpj_parts.append(f"PIX: {org.pix_key}")
    if cnpj_parts:
        pdf_canvas.drawCentredString(center, cursor_y, "   |   ".join(cnpj_parts))
        cursor_y -= 0.45 * cm

    bank_parts = []
    if org.bank_agency:
        bank_parts.append(f"AG. {org.bank_agency}")
    if org.bank_account:
        bank_parts.append(f"C/C. {org.bank_account}")
    if org.bank_name:
        bank_parts.append(org.bank_name)
    if bank_parts:
        pdf_canvas.drawCentredString(center, cursor_y, "   |   ".join(bank_parts))
    cursor_y -= 0.8 * cm

    pdf_canvas.setLineWidth(0.8)
    pdf_canvas.line(left_margin, cursor_y, right_margin, cursor_y)
    cursor_y -= 1 * cm

    return cursor_y


def _draw_body(pdf_canvas, transaction, cursor_y, left_margin, right_margin, org):
    content_width = right_margin - left_margin

    receipt_no = f"R{transaction.pk:05d}"
    formatted = format_brl(transaction.amount)

    pdf_canvas.setFont("Helvetica-Bold", 12)
    pdf_canvas.drawString(left_margin, cursor_y, f"RECIBO Nº {receipt_no}")
    pdf_canvas.drawRightString(right_margin, cursor_y, formatted)
    cursor_y -= 1.2 * cm

    words = amount_to_words(transaction.amount)
    investor = transaction.adoption.investor.name if transaction.adoption else None

    signer = org.president_name or org.short_name
    body = f"Eu, {signer}, recebi {formatted} ({words})"
    if investor:
        body += f" do irmão {investor}"
    body += " como oferta para Missões e Evangelismo desta agência"
    if transaction.description:
        body += f" (ref. {transaction.description})"
    body += ". Que o Senhor o abençoe e o recompense grandemente."

    pdf_canvas.setFont("Helvetica", 11)
    lines = simpleSplit(body, "Helvetica", 11, content_width)
    for line in lines:
        pdf_canvas.drawString(left_margin, cursor_y, line)
        cursor_y -= 0.55 * cm

    return cursor_y


def _draw_date_and_signature(
    pdf_canvas, transaction, cursor_y, center, right_margin, org
):
    cursor_y -= 1.5 * cm

    transaction_date = transaction.date
    city_prefix = f"{org.receipt_city}, " if org.receipt_city else ""
    date_str = (
        f"{city_prefix}{transaction_date.day:02d} de "
        f"{MONTHS_PT[transaction_date.month]} de {transaction_date.year}"
    )
    pdf_canvas.drawRightString(right_margin, cursor_y, date_str)

    cursor_y -= 3 * cm

    pdf_canvas.line(center - 4 * cm, cursor_y, center + 4 * cm, cursor_y)
    cursor_y -= 0.5 * cm
    pdf_canvas.setFont("Helvetica-Bold", 10)
    pdf_canvas.drawCentredString(center, cursor_y, org.president_name or org.short_name)
    cursor_y -= 0.45 * cm
    pdf_canvas.setFont("Helvetica", 9)
    pdf_canvas.drawCentredString(center, cursor_y, org.president_role)


def generate_receipt_pdf(transaction):
    org = _get_org_settings()
    buffer = io.BytesIO()
    width, height = A4
    pdf_canvas = canvas.Canvas(buffer, pagesize=A4)

    left_margin = 2.5 * cm
    right_margin = width - 2.5 * cm
    center = width / 2

    cursor_y = height - 3 * cm
    cursor_y = _draw_header(
        pdf_canvas, center, cursor_y, left_margin, right_margin, org
    )
    cursor_y = _draw_body(
        pdf_canvas, transaction, cursor_y, left_margin, right_margin, org
    )
    _draw_date_and_signature(
        pdf_canvas, transaction, cursor_y, center, right_margin, org
    )

    pdf_canvas.save()
    buffer.seek(0)
    return buffer
