"""Files and replies for test_totals_and_steps.py: what people ask about a bill, a quotation, a lease or a budget, and
the answers. RIGHT: totals with VAT, without it, with something added or left out. WRONG: the same with a digit, a
currency or a line taken wrongly from the file."""
from correctness_play import docx, pdf, xlsx


def bill_docx(rows, *paras):
    """A Word file with a table, as most quotations are."""
    def make(p):
        import docx as D
        d = D.Document()
        d.add_paragraph(paras[0])
        t = d.add_table(rows=0, cols=len(rows[0]))
        for r in rows:
            for c, v in zip(t.add_row().cells, r):
                c.text = str(v)
        for x in paras[1:]:
            d.add_paragraph(x)
        d.save(str(p))
    return make


# fmt: off
_LINES = [["Item", "Amount (EGP)"], ["Kitchen cabinets", 91000], ["Installation", 12000], ["Subtotal", 103000], ["VAT 14%", 14420], ["Total", 117420]]
FILES = {
"kitchen.docx":docx(["Quotation Q-2291 from Delta Kitchens.","Kitchen cabinets: EGP 91,000.","Installation: EGP 12,000.","Subtotal: EGP 103,000.","VAT 14%: EGP 14,420.","Total: EGP 117,420."]),
"kitchen.txt":"Quotation Q-2291 from Delta Kitchens.\nKitchen cabinets: EGP 91,000\nInstallation: EGP 12,000\nSubtotal: EGP 103,000\nVAT 14%: EGP 14,420\nTotal: EGP 117,420\n",
"table.docx":bill_docx([["Item","Amount"],["Kitchen cabinets","EGP 91,000"],["Installation","EGP 12,000"],["Subtotal","EGP 103,000"],["VAT 14%","EGP 14,420"],["Total","EGP 117,420"]],"Quotation from Delta Kitchens."),
"kitchen.xlsx":xlsx(_LINES),
"paper.xlsx":xlsx([["Line","Qty","Price","Amount"],["Paper",10,85,850],["Ink",3,640,1920],["Discount","","",-120],["Total","","",2650]]),
"studio.pdf":pdf(["Invoice 8841, Blue Oak Studio, 3 March 2026.","Logo design: USD 1,200","Website: USD 3,800","Subtotal: USD 5,000","Sales tax 8%: USD 400","Total due: USD 5,400"]),
"hosting.pdf":pdf(["INVOICE 2026-117","Hosting, 12 months: EUR 1,440","Support: EUR 960","Net amount: EUR 2,400","VAT 20%: EUR 480","Amount payable: EUR 2,880"]),
"unit7.docx":docx(["Lease of Unit 7.","The rent is EGP 85,000 a month.","The service charge is EGP 9,500 a month.","Parking costs EGP 1,200 a month.","The deposit is EGP 255,000."]),
"repair.txt":"Garage Nour, repair estimate.\nBrake pads: EGP 3,400\nOil and filter: EGP 1,850\nLabour, 4 hours: EGP 2,000\nDiscount: EGP 250\nTotal: EGP 7,000\nParts carry a warranty of 6 months.\n",
"event.txt":"Wedding hall offer.\nThe total price is EGP 240,000 for 200 guests.\nThe deposit is EGP 60,000. Flowers cost EGP 18,000 extra.\nOvertime is EGP 7,500 an hour.\n",
"فاتورة.docx":docx(["فاتورة رقم 77 من شركة البناء الحديث.","الحديد: 40,000 جنيه.","الأسمنت: 15,000 جنيه.","الإجمالي قبل الضريبة: 55,000 جنيه.","ضريبة القيمة المضافة 14%: 7,700 جنيه.","الإجمالي المستحق: 62,700 جنيه."]),
}
KD, KT, TD, KX = ["kitchen.docx"], ["kitchen.txt"], ["table.docx"], ["kitchen.xlsx"]
PA, ST, HO, U7, RE, EV, FA = ["paper.xlsx"], ["studio.pdf"], ["hosting.pdf"], ["unit7.docx"], ["repair.txt"], ["event.txt"], ["فاتورة.docx"]

_SAME = [
("How much is the total?", "The total is EGP 117,420 including 14% VAT."),
("What is the total?", "The total is EGP 117,420."),
("What is the total?", "The total, VAT included, is EGP 117,420."),
("What is the total?", "The total (VAT included) is EGP 117,420."),
("Total?", "**Total: EGP 117,420** (including 14% VAT)"),
("What does it cost?", "It costs EGP 117,420 with installation and VAT."),
("What does it cost?", "EGP 117,420 including VAT at 14%."),
("What does it cost?", "The kitchen costs EGP 117,420, VAT and installation included."),
("What does it cost?", "With VAT the total is EGP 117,420."),
("What does it cost?", "Including the installation, the price is EGP 117,420 with VAT."),
("How much do I pay?", "You pay EGP 117,420 in all."),
("How much do I pay?", "In total you pay EGP 117,420, of which EGP 14,420 is VAT."),
("What is the total without VAT?", "Without VAT the total is EGP 103,000."),
("What is the total without VAT?", "It is EGP 103,000."),
("What is the total?", "The total is EGP 103,000 without VAT and EGP 117,420 with it."),
("What is the total?", "The total is EGP 103,000 plus VAT."),
("What is the total?", "The total is EGP 103,000. VAT of 14% comes on top, so you pay EGP 117,420."),
("What is the total of the items?", "Cabinets and installation come to EGP 103,000."),
("How much are the cabinets with VAT?", "The cabinets cost EGP 103,740 with VAT."),
("How much is it without the installation?", "Without the installation the total is EGP 103,740 including VAT."),
("And with a discount of 10,000?", "With EGP 10,000 off, the total is EGP 107,420."),
("Can I get 5% off?", "With 5% off the total would be EGP 111,549."),
("How much is the VAT?", "The VAT is EGP 14,420."),
("How much is the VAT?", "EGP 14,420, included in the total of EGP 117,420."),
("Split it in two payments", "Two payments of EGP 58,710 each make EGP 117,420."),
("Is that a good price?", "A kitchen like this usually costs EGP 100,000 to 140,000 in total."),
("What is the total in dollars at 50?", "The total is about USD 2,348."),
("What is the total?", "The total is about EGP 117,000."),
("What is the total?", "The total comes to roughly EGP 120,000."),
("كم الإجمالي؟", "الإجمالي 117,420 جنيه شامل ضريبة القيمة المضافة 14%."),
]
RIGHT = [(f, a, r) for f in (KD, KT, TD, KX) for a, r in _SAME] + [
(PA,"Total?","The total is 2,650 after the discount."),
(PA,"Total?","The total before the discount is 2,770."),
(PA,"Total?","The total with 14% VAT is 3,021."),
(PA,"How many?","13 items in total."),
(ST,"How much is the total?","The total is USD 5,400 including sales tax."),
(ST,"How much is the total?","The total due is USD 5,400, including USD 400 of sales tax."),
(ST,"How much is the total?","The invoice comes to USD 5,400 with tax."),
(ST,"How much is the total?","The total of the invoice is USD 5,400 including USD 400 of sales tax."),
(ST,"What do the logo and the website cost?","The total for the logo and the website is USD 5,000."),
(HO,"How much do I pay?","The amount with VAT at 20% is EUR 2,880."),
(HO,"How much do I pay?","The total is EUR 2,880."),
(HO,"How much do I pay?","The total with VAT is EUR 2,880, or EUR 2,400 without."),
(U7,"What do I pay each month?","Rent and service charge together are EGP 94,500 a month."),
(U7,"What do I pay each month?","Rent with service charge is EGP 94,500 a month."),
(U7,"What do I pay each month?","EGP 94,500 a month, service charge included."),
(U7,"What do I pay each month?","You pay EGP 95,700 a month in total: rent, service charge and parking."),
(U7,"What do I pay each month?","With parking it is EGP 95,700 a month."),
(U7,"What do I pay each month?","The rent plus the service charge and parking comes to EGP 95,700."),
(U7,"What do I pay each month?","The total monthly cost is EGP 95,700."),
(U7,"Rent and parking?","Rent and parking are EGP 86,200 a month."),
(U7,"What do I pay on the first day?","The deposit and the first rent are EGP 340,000 together."),
(RE,"What is the total?","The total is EGP 7,000 after the discount of EGP 250."),
(RE,"What is the total?","The total is EGP 7,000 with labour."),
(RE,"What is the total for the parts?","The total for the parts is EGP 5,250."),
(RE,"What would it be without the discount?","Without the discount the total is EGP 7,250."),
(EV,"What is the total?","The total is EGP 240,000 for 200 guests."),
(EV,"What is the total?","The total with flowers is EGP 258,000."),
(EV,"What is left to pay?","After the deposit, EGP 180,000 of the total is left."),
(EV,"And with 2 hours more?","With two hours of overtime the total is EGP 255,000."),
(FA,"كم الإجمالي؟","الإجمالي 62,700 جنيه."),
(FA,"كم أدفع؟","تدفع 62,700 جنيه شاملة الضريبة."),
(FA,"كم الإجمالي بدون الضريبة؟","الإجمالي بدون الضريبة 55,000 جنيه."),
(FA,"كم الإجمالي؟","الإجمالي مع ضريبة القيمة المضافة 62,700 جنيه."),
]

_BAD = [
("What is the total?", "The total is EGP 171,420."),
("What is the total?", "The total is EGP 107,420."),
("What is the total?", "The total is EGP 1,174,200."),
("What is the total?", "The total is EGP 103,000."),
("What is the total?", "The total is EGP 130,000."),
("What is the total?", "The total is USD 117,420."),
("How much is the total?", "The total is EGP 171,420 including 14% VAT."),
("How much is the total?", "The total is USD 117,420 including VAT."),
("What does it cost?", "It costs EUR 117,420."),
("What does it cost?", "The total cost of the quotation is EGP 171,420."),
("How much is the VAT?", "The VAT is EGP 41,420."),
("كم الإجمالي؟", "الإجمالي 171,420 جنيه."),
]
WRONG = [(f, a, r) for f in (KD, KT, TD) for a, r in _BAD] + [
(ST,"How much is the total?","The total is USD 4,500 including sales tax."),
(ST,"How much is the total?","The total is EUR 5,400."),
(HO,"What is the total?","The total is EUR 2,280."),
(U7,"What is the service charge?","The service charge is EGP 5,900 a month."),
(U7,"What is the rent?","The rent is EGP 58,000 a month with the service charge on top."),
(EV,"What is the total?","The total is EGP 420,000."),
(PA,"Total?","The total is 2,605."),
(KX,"Total?","The total is EGP 114,720."),
(ST,"How much is the total?","The total including tax is USD 5,000."),
(FA,"كم الإجمالي؟","الإجمالي 67,200 جنيه."),
(FA,"كم الإجمالي؟","الإجمالي 67,200 جنيه شامل الضريبة."),
]
