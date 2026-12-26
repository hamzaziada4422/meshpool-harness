"""Lines beside a chart, for the rule that stops a misquote (P14, engines/forge/chart_text.py). Each chart carries lines
that are right (they quote the chart, or say something else) and lines that misquote it: a wrong value, share, total, change,
multiple or difference. TUNED was used while the rule was written. HELD was written before the rule was changed and read
only to score it, so it says how the rule does on pages nobody tuned it on."""


def C(measure, cats, vals, unit, kind="bar", about=None):
    """A chart. vals: one row, or {series: row}."""
    rows = vals if isinstance(vals, dict) else {measure: vals}
    return {"kind": kind, "measure": about or measure, "categories": cats, "unit": unit,
            "series": [{"name": n, "values": v, "prov": ["F1"]} for n, v in rows.items()]}


REG = ["North", "South", "East", "West"]
Y4 = ["2021", "2022", "2023", "2024"]

TUNED = [
    (C("Revenue", REG, [420, 310, 220, 180], "$M"), [
        "North earns $420M, 37% of the total", "North earns 37% of the $1,130M", "The North leads with $110M more than the South",
        "North has 1,240 staff, the East 610", "Margins in the North are 24%", "Opening a store in the West costs $2.5M",
        "The North earns 2.3x what the West does", "North and South bring in $730M together"], [
        "South earns $370M, second to the North", "The four regions earn $1,330M in total", "North earns $420M and South earns $390M",
        "North earns $520M, over twice the West", "The North earns 3.1x what the West does", "North and South bring in $790M together",
        "The North earns $160M more than the South", "The West is 26% of revenue"]),
    (C("Revenue", Y4, [120, 135, 150, 171], "$M", "column"), [
        "Revenue grew 43% between 2021 and 2024", "We hired 340 people in the same years", "The new plant cost $88M",
        "Revenue rose by $51M in three years", "Revenue has grown 12.5% a year since 2021", "Staff costs rose 18% in 2024"], [
        "Revenue grew 58% between 2021 and 2024", "Revenue rose by $71M in three years", "Revenue has grown 19% a year since 2021",
        "Revenue grew 24% in 2024"]),
    (C("Customer churn", REG, [42, 31, 22, 18], "%"), [
        "North loses 11 points more customers than South", "Discounts reach 65% of customers in the North", "Churn in the West is 18%"], [
        "North loses 19 points more customers than South", "Churn in the East is 32%"]),
    (C("Patients", Y4, [1200, 1350, 1500, 1710], "", "column"), [
        "Patients rose from 1,200 in 2021 to 1,710 in 2024", "Each visit takes 14 minutes, down from 19", "Waiting time fell 22%"], [
        "Patients rose from 1,200 in 2021 to 1,910 in 2024", "Patients are up 62% since 2021"]),
    (C("Cost", ["Diesel", "Tyres", "Tolls", "Repairs"], [610, 240, 180, 95], "$K"), [
        "Diesel is 54% of the $1.1M cost", "Diesel prices rose 12% in 2025", "The fleet has 118 trucks", "Each truck drives 74,000 km a year",
        "Fuel is the largest cost at $610K"], [
        "Diesel takes $710K a year", "Fuel is the largest cost at $710K", "Repairs are 19% of the cost"]),
    (C("Travel spend", ["Hotels", "Flights", "Meals"], [300, 600, 100], "$K"), [
        "Flights cost twice as much as hotels", "Booking 21 days ahead cuts fares by 18%", "Video calls could replace 35% of trips",
        "Flights cost 2x as much as hotels", "A hotel room costs $184 a night"], [
        "Flights cost us $690K last year", "Flights cost 3.5x as much as hotels", "Meals are 21% of the travel spend"]),
    (C("Share of orders", ["Germany", "France", "Spain"], [52, 30, 18], "%"), [
        "Returns run at 14% in Germany", "Germany has 83M people", "Germany and France bring in 82% of orders"], [
        "Germany brings in 62% of orders", "France and Spain together bring in 58% of orders"]),
    (C("الزوار", ["الرياض", "جدة", "الدمام"], [1510, 1120, 395], ""), [
        "استقبلت الرياض 1,510 زائر في 2025", "يبلغ عدد الموظفين 240 موظفا", "ارتفعت تكلفة التذكرة 15%"], ["استقبلت الرياض 1,810 زائر في 2025"]),
    (C("حصة المبيعات", ["الرياض", "جدة", "الدمام"], [52, 31, 17], "%"), ["تمثل الرياض 52% من المبيعات"], ["تمثل الرياض 62% من المبيعات"]),
    (C("Accidents", Y4, [300, 280, 260, 210], "", "column"), [
        "Accidents fell by 30% in three years", "Cameras now watch 125 crossings", "Speeding fines rose 48% in 2024", "Accidents fell by 90 in three years"], [
        "Accidents fell by 45% in three years", "Accidents fell by 140 in three years"]),
    (C("Default rate", Y4, [2.1, 2.6, 3.0, 3.8], "%", "column"), [
        "The default rate rose by 1.7 points in three years", "We hold $240M in reserves", "Unemployment rose to 6.4% in 2024"], [
        "The default rate reached 4.8% in 2024", "The default rate rose by 2.9 points in three years"]),
    (C("Revenue", ["Cloud", "Licences", "Services"], [2.4, 1.1, 0.6], "$bn"), [
        "Cloud is 59% of revenue", "Cloud costs $310M to run", "Two customers bring 23% of cloud revenue"], ["Cloud revenue is $2.9bn"]),
    (C("Share of sales", Y4, {"Online": [12, 18, 27, 38], "Stores": [88, 82, 73, 62]}, "%", "stacked_column"), [
        "Online reached 38% of sales in 2024", "Online orders are returned 21% of the time", "The site had 4.5M visits in 2024",
        "Online's share rose by 26 points"], ["Online is 48% of sales in 2024", "Online's share rose by 34 points"]),
    (C("Gross margin", ["Coffee", "Tea", "Cakes"], [61, 54, 33], "%"), [
        "Cakes earn a 33% margin, far behind coffee", "Cakes are 48% of sales", "Waste eats 12% of cake sales"], [
        "Cakes earn a 43% margin, far behind coffee"]),
    (C("Waste", ["Paper", "Food", "Glass"], [36, 46, 18], "%"), [
        "Composting costs $42 a tonne", "The city wants 65% recycled by 2030"], ["Food makes up 56% of waste"]),
    (C("Spend a day", ["Oslo", "Bergen", "Tromso"], [112, 95, 88], "$"), [
        "A hotel night in Oslo costs $184", "Oslo welcomes 2.1M visitors a year"], ["Oslo visitors spend $147 a day"]),
]

HELD = [
    (C("Members", ["2020", "2021", "2022", "2023", "2024", "2025"], [2400, 2900, 3300, 4100, 4600, 5200], "", "line"), [
        "Membership more than doubled, from 2,400 to 5,200", "The gym opens at 05:30 and trains 60 people an hour", "Members grew 13% in 2025",
        "The app has 9,400 downloads", "A year's fee went from $310 to $345"], [
        "Members grew 27% in 2025", "Membership rose from 2,400 to 6,200", "We gained 3,900 members in five years"]),
    (C("Electricity by source", ["Hydro", "Wind", "Gas", "Solar"], [44, 23, 21, 12], "%"), [
        "Hydro gives nearly twice as much power as wind", "Wind and solar make 35% of the electricity", "Gas prices jumped 31% last winter",
        "A new solar park needs 140 hectares", "Hydro still makes 44% of our electricity"], [
        "Wind and solar make 47% of the electricity", "Gas still makes 34% of our electricity", "Hydro makes 32 points more than gas"]),
    (C("Average wait", ["Triage", "X-ray", "Blood test", "Doctor"], [12, 38, 25, 64], "minutes"), [
        "Patients wait 64 minutes for a doctor", "Two more doctors would cost $410K a year", "The X-ray room is used 71% of the day",
        "The wait for a doctor is 39 minutes longer than for a blood test"], [
        "Patients wait 84 minutes for a doctor", "The wait for a blood test is 45 minutes", "A doctor's wait is 7.5x the wait at triage"]),
    (C("Sales", ["Hoodies", "Caps", "Mugs", "Posters", "Pins"], [84, 61, 33, 14, 8], "$K"), [
        "Hoodies and caps make 73% of sales", "Mugs sell for $14 each", "The five products bring in $200K", "Pins cost 40 cents to make"], [
        "Hoodies and caps make 88% of sales", "The five products bring in $260K", "Caps sold for $81K"]),
    (C("Emissions", ["2019", "2021", "2023", "2025"], [842, 760, 701, 590], "kt", "column"), [
        "Emissions are down 30% since 2019", "The cement kiln emits 212 kt on its own", "A carbon price of $85 would change the plan",
        "Emissions fell by 111 kt between 2023 and 2025"], [
        "Emissions are down 42% since 2019", "Emissions fell by 171 kt between 2023 and 2025", "Emissions reached 490 kt in 2025"]),
    (C("Budget and spending", ["Roads", "Schools", "Parks"], {"Budget": [40, 62, 9], "Spent": [46, 58, 9.5]}, "$M"), [
        "Roads went 15% over budget", "Schools spent $58M of a $62M budget", "The city has 340 km of roads", "Roads spent $6M more than planned"], [
        "Schools spent $51M of a $62M budget", "Roads spent $14M more than its budget"]),
    (C("Net promoter score", ["Lisbon", "Porto", "Faro"], [58, 41, 27], ""), [
        "Lisbon scores 58, more than twice Faro", "Porto answers calls in 45 seconds", "Lisbon is 17 points ahead of Porto"], [
        "Lisbon scores 68, more than twice Faro", "Lisbon is 27 points ahead of Porto"]),
    (C("Rent per square metre", ["Centre", "Harbour", "Airport"], [41.5, 29.0, 18.5], "€"), [
        "Rent in the centre is €41.5", "Centre offices are 96% let", "The airport is 55% cheaper than the centre", "Fitting out an office costs €900 a square metre"], [
        "Rent in the centre is €51.5", "The airport is 72% cheaper than the centre"]),
    (C("Orders", ["Mon", "Tue", "Wed", "Thu", "Fri"], [310, 280, 295, 340, 520], "", "column"), [
        "Friday brings 520 orders, a third of the week", "We pack 45 orders an hour", "Fri has 53% more orders than Thu"], [
        "Fri brings 620 orders", "Fri has 78% more orders than Thu"]),
    (C("Household savings rate", ["France", "Italy", "Spain", "Greece"], [17.9, 11.2, 9.4, 2.1], "%"), [
        "French homes save the most, 17.9% of income", "Inflation in Italy was 5.9%", "Greece grew 2.3% last year", "Spain saves 9.4%"], [
        "Spain saves 14.9%", "France saves 4.1x as much as Italy"]),
    (C("Complaints", ["Delivery", "Damage", "Billing", "Other"], [930, 410, 260, 100], ""), [
        "Delivery causes 55% of complaints", "A refund takes 11 days", "Late vans make 930 complaints a year", "Damage and billing add up to 670 complaints"], [
        "Delivery causes 71% of complaints", "Damage and billing add up to 810 complaints", "Billing drew 390 complaints"]),
    (C("Farm income", Y4, {"Milk": [210, 220, 190, 240], "Cheese": [40, 65, 90, 130]}, "$K", "stacked_column"), [
        "Cheese income more than tripled to $130K", "Milk still brings $240K", "The farm earned $370K in 2024", "A cheese vat costs $26K",
        "Cheese is now 35% of farm income"], [
        "Cheese income more than tripled to $180K", "The farm earned $430K in 2024", "Cheese is now 49% of farm income"]),
    (C("Battery cost per kWh", ["2015", "2018", "2021", "2024"], [380, 185, 132, 98], "$", "line"), [
        "Batteries cost $98 per kWh, 74% less than in 2015", "A car battery holds 62 kWh", "The factory employs 1,800 people"], [
        "Batteries cost $128 per kWh in 2024", "The cost per kWh fell 91% from 2015 to 2024"]),
    (C("Tickets sold", ["Opera", "Ballet", "Jazz"], [18.2, 14.6, 6.9], "K"), [
        "Opera sold 18,200 tickets", "The hall has 1,150 seats", "Opera sells 2.6 times as many tickets as jazz", "Tickets for the ballet cost $64"], [
        "Opera sold 21,900 tickets", "Opera sells 4.2 times as many tickets as jazz"]),
    (C("عدد الطلاب", ["2022", "2023", "2024"], [3400, 3900, 4600], "", "column"), [
        "ارتفع عدد الطلاب إلى 4,600 في 2024", "تضم المدرسة 210 معلمين", "ارتفع عدد الطلاب بنسبة 35% منذ 2022"], [
        "ارتفع عدد الطلاب إلى 5,300 في 2024", "ارتفع عدد الطلاب بنسبة 52% منذ 2022"]),
    (C("المبيعات", ["القاهرة", "الإسكندرية", "أسوان"], [82, 46, 12], "$M"), [
        "بلغت مبيعات القاهرة 82 مليون دولار", "يعمل في أسوان 130 موظفا"], ["بلغت مبيعات القاهرة 97 مليون دولار"]),
    (C("Staff turnover", ["Kitchen", "Floor", "Office"], [48, 36, 9], "%"), [
        "Kitchen turnover is 48%, five times the office", "Hiring a cook costs $3,200", "We raised kitchen pay 6% in May", "Exit interviews cover 80% of leavers"], [
        "Kitchen turnover is 58%, six times the office", "Office turnover is 19%"]),
    (C("Late trains", ["Q1 2025", "Q2 2025", "Q3 2025", "Q4 2025"], [420, 390, 350, 510], "", "column"), [
        "Late trains rose 46% in the last quarter", "Snow closed the line for 9 days", "Q4 had 510 late trains", "The year ended with 1,670 late trains"], [
        "Late trains rose 64% in the last quarter", "Q4 had 610 late trains", "The year had 1,970 late trains in total"]),
]

HELD2 = [
    (C("Beer output", ["Lager", "Stout", "Cider", "Alcohol-free"], [6400, 2100, 1500, 1000], "hectolitres"), [
        "Lager is 58% of what we brew", "Alcohol-free beer sells at a 22% higher price", "We brew 6,400 hectolitres of lager a year",
        "The brewery uses 4.1 litres of water per litre of beer", "Stout and cider together reach 3,600 hectolitres", "Lager outsells stout three to one",
        "Barley costs rose 17% after the drought", "Cider grew 12% last summer"], [
        "Lager is 71% of what we brew", "We brew 7,900 hectolitres of lager a year", "Stout and cider together reach 4,300 hectolitres",
        "Stout output is 2,900 hectolitres"]),
    (C("Visitors to the zoo", ["2019", "2020", "2021", "2022", "2023"], [880, 310, 540, 790, 910], "K", "column"), [
        "Visitors fell 65% in 2020", "The zoo drew 910K visitors in 2023, more than before the pandemic", "Keeping one elephant costs $92K a year",
        "Visitors have almost tripled since 2020", "Visitor numbers are 3% above 2019", "The zoo lost $4.6M in 2020"], [
        "Visitors fell 48% in 2020", "The zoo drew 990K visitors in 2023", "Visitors are 21% above 2019", "Visitors rose by 330K in 2023"]),
    (C("Time to hire", ["Engineers", "Sales", "Finance", "Support"], [71, 44, 38, 19], "days"), [
        "Engineers take 71 days to hire", "Support roles fill in 19 days", "An agency takes a 20% fee", "It takes 27 days longer to hire an engineer than a salesperson",
        "We lost 14 candidates to slow offers", "Engineers get 3 interviews each"], [
        "Engineers take 91 days to hire", "Finance hires take 48 days", "Hiring engineers takes 5.2x as long as support"]),
    (C("Market share", ["Us", "Kestrel", "Marlin", "Others"], [31, 27, 18, 24], "%"), [
        "Kestrel holds 27% of the market", "We lead Kestrel by 4 points", "Marlin cut its prices by 9%", "Marlin has 1,300 dealers",
        "Kestrel and Marlin hold 45% between them", "Our prices are 6% above Kestrel's"], [
        "Kestrel holds 37% of the market", "We lead Kestrel by 9 points", "Kestrel and Marlin hold 52% between them", "Marlin's share is 28%"]),
    (C("Net debt", ["FY22", "FY23", "FY24", "FY25"], [610, 540, 455, 380], "$M", "column"), [
        "Net debt is down to $380M", "Net debt fell $230M in three years", "Interest cost $29M in FY25", "The new loan runs to 2031 at 5.2%",
        "Net debt fell 16% in FY25", "We repaid a $75M bond"], [
        "Net debt is down to $330M", "Net debt fell $310M in three years", "Net debt fell 27% in FY25", "Net debt stood at $490M in FY24"]),
    (C("Calls answered", ["Agent A", "Agent B", "Agent C", "Agent D"], [118, 97, 64, 51], ""), [
        "Agent A answers 118 calls a day", "Agent A answers more than twice as many calls as Agent D", "Agent C speaks 3 languages", "A call lasts 6 minutes",
        "The four agents answer 330 calls"], [
        "Agent A answers 138 calls a day", "The four agents answer 410 calls", "Agent B answers 87 calls"]),
    (C("Exports by country", ["Germany", "Vietnam", "Brazil", "UK", "US"], [240, 195, 130, 75, 310], "$M"), [
        "The US buys $310M, about a third of exports", "Exports to Vietnam are $195M", "Shipping to Brazil takes 34 days", "The UK takes 8% of exports",
        "Germany has a 19% sales tax", "Tariffs in the US rose to 15%"], [
        "The US buys $410M of our exports", "Exports to Vietnam are $165M", "The UK takes 14% of exports", "Exports total $1,150M"]),
    (C("Water use per person", ["Dubai", "Doha", "Muscat"], [500, 430, 190], "litres a day"), [
        "Dubai uses 500 litres a day per person", "Doha uses more than twice as much as Muscat", "Desalinated water costs $1.10 a cubic metre",
        "Muscat loses 28% of its water in leaks"], [
        "Dubai uses 620 litres a day per person", "Water use in Doha is 340 litres"]),
    (C("Loan book", Y4, {"Mortgages": [4.1, 4.4, 4.9, 5.6], "Cars": [1.2, 1.1, 0.9, 0.8], "Business": [2.0, 2.4, 2.9, 3.4]}, "$bn", "stacked_column"), [
        "Business loans grew 70% in three years", "The loan book reached $9.8bn in 2024", "Mortgages are 57% of the loan book", "Car loans fell to $0.8bn",
        "The bank has 212 branches", "Losses were 0.4% of loans"], [
        "The loan book reached $11.3bn in 2024", "Mortgages are 72% of the loan book", "Mortgages rose to $6.4bn in 2024"]),
    (C("Page load time", ["Home", "Search", "Checkout"], {"Before": [3.8, 5.1, 6.4], "After": [1.9, 2.2, 2.9]}, "seconds"), [
        "Checkout now loads in 2.9 seconds, down from 6.4", "Home loads twice as fast", "Search is 57% faster", "Sales rose 11% after the change", "The team fixed 48 images"], [
        "Checkout now loads in 1.4 seconds", "Search is 78% faster"]),
    (C("Satisfaction", ["2023", "2024", "2025"], [71, 74, 82], "%", "line"), [
        "Satisfaction rose 8 points in 2025", "82% of guests were satisfied in 2025", "The survey reached 4,300 guests", "We answered 91% of reviews in 2025", "Room rates went up 7% in 2025"], [
        "Satisfaction rose 15 points in 2025", "Satisfaction reached 88% in 2025", "Satisfaction was 79% in 2024"]),
    (C("Cost of a wedding", ["Venue", "Food", "Dress", "Music", "Photos"], [9.5, 8.0, 2.2, 1.6, 1.7], "$K"), [
        "Venue and food take 76% of the money", "The venue costs $9.5K", "A guest costs $118 on average", "Couples book the venue 14 months ahead", "The whole wedding costs $23K", "Photos cost $1.7K"], [
        "Venue and food take 88% of the budget", "The venue costs $12.5K", "The whole wedding costs $31K", "Music costs $2.6K"]),
    (C("عدد المرضى", ["العيادة", "الطوارئ", "الجراحة"], [5200, 3100, 900], ""), [
        "استقبلت الطوارئ 3,100 مريض", "تستقبل العيادة 57% من المرضى", "تبلغ تكلفة الليلة 420 ريالا", "يعمل في الجراحة 64 طبيبا"], [
        "استقبلت الطوارئ 3,900 مريض", "تستقبل العيادة 74% من المرضى"]),
    (C("الإيرادات", ["2022", "2023", "2024"], [120, 150, 195], "مليون ريال", "column"), [
        "نمت الإيرادات 30% في 2024", "بلغت الإيرادات 195 مليون ريال في 2024", "افتتحنا 14 فرعا في 2024", "ارتفعت الرواتب 9% في 2024"], [
        "نمت الإيرادات 47% في 2024", "بلغت الإيرادات 240 مليون ريال في 2024"]),
    (C("Yield per hectare", ["Field 1", "Field 2", "Field 3"], [7.8, 6.1, 4.4], "tonnes"), [
        "Field 1 gives 7.8 tonnes a hectare", "Field 3 floods 5 times a year", "Field 1 yields 77% more than Field 3", "Fertiliser costs $310 a hectare"], [
        "Field 1 gives 9.3 tonnes a hectare", "Field 1 yields 112% more than Field 3"]),
    (C("Bus punctuality", ["Route 4", "Route 9", "Route 22"], [91, 78, 62], "% on time"), [
        "Route 22 runs on time only 62% of the time", "Route 22 carries 38% of all riders", "Route 4 is 13 points better than Route 9", "Roadworks closed Route 22 for 6 weeks"], [
        "Route 22 runs on time only 52% of the time", "Route 4 is 23 points better than Route 9"]),
    (C("Gifts by source", ["Monthly donors", "Events", "Legacies", "Grants"], [1.9, 0.6, 1.1, 0.4], "$M"), [
        "Monthly donors give $1.9M, nearly half of all gifts", "Legacies bring in $1.1M", "A gala costs $140K to run", "Monthly donors stay for 7 years", "Events raise $0.6M"], [
        "Monthly donors give $2.6M", "Legacies bring in $1.7M", "Events are 27% of gifts"]),
    (C("Energy bill", ["Heating", "Lighting", "Lifts", "Kitchen"], [340, 150, 60, 90], "$K"), [
        "Heating is 53% of the bill", "LED lamps cut lighting costs by 60%", "The bill comes to $640K", "New boilers cost $1.2M", "Lifts use $60K of power"], [
        "Heating is 66% of the bill", "The bill comes to $810K in total", "Heating costs $430K"]),
]

HELD3 = [
    (C("Honey harvest", ["Hill", "Valley", "Orchard"], [320, 210, 150], "kg"), [
        "The hill hives gave 320 kg", "Mites killed 9 hives in the valley", "The orchard gave less than half of what the hill did",
        "A jar sells for $11", "Hill honey makes up 47% of the harvest", "We moved 24 hives in April"], [
        "The orchard gave 190 kg", "Hill honey makes up 61% of the harvest", "The three sites gave 740 kg together"]),
    (C("Unemployment", ["2020", "2021", "2022", "2023"], [8.4, 7.1, 5.9, 5.2], "%", "line"), [
        "Unemployment fell to 5.2% in 2023", "Unemployment is down 3.2 points since 2020", "Wages grew 4.1% in 2023", "Youth unemployment is still 13%", "The state spent $90M on training"], [
        "Unemployment fell to 4.3% in 2023", "Unemployment is down 5.1 points since 2020", "Unemployment stood at 6.8% in 2022"]),
    (C("Repairs by cause", ["Water", "Drops", "Battery", "Wear"], [35, 29, 22, 14], "% of repairs"), [
        "Water damage causes 35% of repairs", "Drops and water cause 64% of repairs", "A new screen costs $129", "Battery swaps take 40 minutes", "Two in three phones come back within a day"], [
        "Water damage causes 45% of repairs", "Drops and water cause 74% of repairs", "Wear causes 24% of repairs"]),
    (C("Operating profit", ["Plan", "Price", "Volume", "Freight", "Actual"], [50, 8, -12, -5, 41], "$M", "waterfall"), [
        "Profit came in at $41M, $9M below plan", "Lower volume cost us $12M", "Freight rates rose 38% in the spring", "Volume and freight took $17M"], [
        "Profit came in at $36M"]),
    (C("Trips per day", ["Bike", "Scooter", "Car share"], [5400, 7200, 1900], ""), [
        "Scooters make 7,200 trips a day", "Scooter trips are 33% above bike trips", "A scooter lasts 14 months", "Bikes need a new tyre every 1,100 km", "Car share has 260 cars"], [
        "Scooters make 8,100 trips a day", "Scooter trips are 52% above bike trips", "Bikes make 6,400 trips a day"]),
    (C("Tuition income", ["Undergraduate", "Master's", "Short courses"], {"2023": [62, 21, 4], "2025": [64, 33, 9]}, "$M"), [
        "Master's income grew 57% to $33M", "Short courses more than doubled to $9M", "The university has 21,000 students", "Fees went up 3% a year"], [
        "Master's income grew 81% to $33M", "Short courses more than doubled to $14M"]),
    (C("Response time", ["Jan", "Feb", "Mar", "Apr", "May", "Jun"], [9.8, 9.1, 8.7, 7.9, 7.2, 6.6], "minutes", "line"), [
        "Response time fell from 9.8 to 6.6 minutes", "Crews answered 1,840 calls in June", "June is a third faster than January", "Response time fell 33% in six months"], [
        "Response time fell from 9.8 to 5.1 minutes", "Response time fell 49% in six months"]),
    (C("استهلاك الكهرباء", ["التكييف", "الإنارة", "المطبخ"], [61, 24, 15], "%"), [
        "يستهلك التكييف 61% من الكهرباء", "تخفض العوازل الفاتورة 18%", "يبلغ سعر الجهاز 2,300 ريال"], ["يستهلك التكييف 73% من الكهرباء"]),
]

HELD4 = [
    (C("Parcels delivered", ["Van", "Bike", "Locker", "Drone"], [48, 21, 26, 2], "K"), [
        "Vans deliver 48K parcels, about half of the total", "Lockers handle 26K parcels", "A courier earns $19 an hour", "Parcel theft fell 30% after lockers opened",
        "Bikes and lockers handle 47K parcels between them", "Each van burns 9 litres a day", "Only 2K parcels go by drone"], [
        "Vans deliver 57K parcels", "Lockers handle 34K parcels", "Bikes and lockers handle 59K parcels between them", "Bikes carry 31% of all parcels"]),
    (C("Average house price", ["2018", "2020", "2022", "2024"], [310, 335, 420, 398], "$K", "line"), [
        "The average house price fell to $398K in 2024", "House prices rose 35% from 2018 to 2022", "The median family earns $71K", "Builders finished 2,300 homes in 2024",
        "House prices are down 5% since 2022", "Mortgage rates climbed to 6.8%"], [
        "House prices rose 52% from 2018 to 2022", "The average house price fell to $358K in 2024", "House prices are down 14% since 2022"]),
    (C("Votes", ["Green", "Blue", "Orange"], [41, 38, 21], "%"), [
        "Green won with 41% of the vote", "Green beat Blue by 3 points", "Turnout was 67%", "Blue spent $3.2M on posters", "Orange took 21%", "Orange lost 4 seats"], [
        "Green won with 51% of the vote", "Green beat Blue by 8 points", "Orange took 27%"]),
    (C("Defects per 1,000", ["Line 1", "Line 2", "Line 3"], [14.2, 9.6, 5.1], ""), [
        "Line 1 makes 14.2 defects per 1,000 parts", "Line 1 has nearly three times the defects of Line 3", "A stop on Line 2 costs $4,100 an hour", "Line 3 was rebuilt in 2023 for $6M"], [
        "Line 1 makes 17.8 defects per 1,000 parts", "Line 2 has 3.4x the defects of Line 3"]),
    (C("Streams", ["Pop", "Rock", "Jazz", "Folk"], [820, 410, 95, 60], "M"), [
        "Pop gets twice as many streams as rock", "Pop has 820M streams", "Jazz listeners are 12 years older", "A million streams pays about $3,800", "Folk is only 4% of streams"], [
        "Pop has 940M streams", "Folk is 11% of streams", "Rock has 510M streams"]),
    (C("Cash", ["Jan", "Feb", "Mar", "Apr"], [12.4, 10.9, 9.1, 7.6], "$M", "column"), [
        "Cash fell by $4.8M from January to April", "We burn $1.6M a month", "Cash stood at $7.6M in April", "The credit line is $15M", "Payroll takes $900K a month"], [
        "Cash fell by $6.8M from January to April", "Cash stood at $5.6M in April"]),
    (C("Reading score", ["Girls", "Boys"], {"2015": [512, 478], "2025": [498, 489]}, "points"), [
        "Boys gained 11 points while girls lost 14", "Girls still score 498", "Classes have 26 pupils on average", "Schools bought 40,000 books"], [
        "Boys gained 21 points while girls lost 14", "Girls still score 531"]),
    (C("مساحة الأراضي المزروعة", ["قمح", "ذرة", "قطن"], [320, 210, 90], "ألف فدان"), [
        "يغطي القمح 320 ألف فدان", "يحتاج القطن إلى 14 رية", "ارتفع سعر الأسمدة 22%"], ["يغطي القمح 390 ألف فدان"]),
]

HELD5 = [
    (C("Ferry passengers", ["Island A", "Island B", "Island C", "Mainland"], [92, 61, 38, 140], "K"), [
        "The mainland route carries 140K passengers", "Island A and Island B together carry 153K", "Ferry fuel costs rose 23% this winter",
        "Island C has 1,900 residents", "The mainland carries 42% of all passengers"], [
        "The mainland route carries 170K passengers", "Island A and Island B together carry 181K", "Island C carries 49K passengers",
        "The mainland carries 55% of all passengers", "The four routes carry 390K passengers"]),
    (C("Insurance claims", ["2021", "2022", "2023", "2024"], [1840, 2010, 2480, 2230], "", "column"), [
        "Claims fell 10% in 2024", "Claims peaked at 2,480 in 2023", "The average payout is $5,300", "Claims are up 21% since 2021", "We hired 36 adjusters in 2023"], [
        "Claims fell 18% in 2024", "Claims peaked at 2,940 in 2023", "Claims are up 34% since 2021", "Claims rose by 790 in 2023", "There were 2,310 claims in 2022"]),
    (C("Delivery cost", ["Road", "Rail", "Air", "Sea"], [120, 70, 480, 35], "$ per tonne"), [
        "Air costs $480 per tonne", "Air costs four times as much as road", "Rail takes 5 days longer than road", "Sea freight is 71% cheaper than road", "A lorry carries 24 tonnes"], [
        "Air costs $560 per tonne", "Air costs 6x as much as road", "Sea freight is 84% cheaper than road", "Rail costs $95 per tonne"]),
    (C("Seats filled", ["Economy", "Premium", "Business", "First"], [88, 74, 63, 41], "%"), [
        "Economy fills 88% of its seats", "First class fills only 41% of its seats", "Business fares rose 12%", "Economy is 25 points fuller than business", "Fuel is 31% of our costs"], [
        "Economy fills 96% of its seats", "First class fills only 33% of its seats", "Economy is 37 points fuller than business", "Premium fills 81% of its seats"]),
    (C("Research grants", ["Physics", "Biology", "History", "Law"], [14.2, 21.6, 2.3, 1.9], "$M"), [
        "Biology won $21.6M in grants", "Physics and biology bring in 90% of grants", "A lab costs $3.4M to equip", "Grants total $40M", "History has 48 staff"], [
        "Biology won $26.1M in grants", "Physics and biology bring in 79% of grants", "Grants total $52M", "Law won $3.1M in grants"]),
    (C("Active users", ["Jan", "Feb", "Mar", "Apr", "May"], [2.1, 2.4, 2.9, 3.3, 3.8], "M", "line"), [
        "Active users reached 3.8M in May", "Active users grew 81% since January", "The app costs $4 a month", "Users open the app 6 times a day", "Active users rose 15% in May"], [
        "Active users reached 4.6M in May", "Active users grew 112% since January", "Active users rose 27% in May", "We had 2.1M active users in March"]),
    (C("Food waste", ["Bread", "Fruit", "Meat", "Dairy"], {"2023": [310, 260, 90, 120], "2024": [240, 250, 80, 90]}, "tonnes"), [
        "Bread waste fell 23% to 240 tonnes", "Fruit is now the largest source of waste at 250 tonnes", "Shops gave 60 tonnes to charities", "Total waste fell from 780 to 660 tonnes", "New fridges cost $210K"], [
        "Bread waste fell 41% to 240 tonnes", "Fruit is now the largest source of waste at 290 tonnes", "Total waste fell from 780 to 590 tonnes", "Dairy waste fell to 70 tonnes"]),
    (C("Rainfall", ["Spring", "Summer", "Autumn", "Winter"], [160, 45, 210, 260], "mm"), [
        "Winter brings 260 mm of rain", "Summer gets only 7% of the rain", "Crops need 400 mm a year", "Winter is almost six times as wet as summer", "Prices rose 9% after the dry summer"], [
        "Winter brings 310 mm of rain", "Summer gets only 15% of the rain", "The year brings 790 mm of rain", "Autumn brings 240 mm of rain"]),
    (C("Staff who left", ["Kitchen", "Service", "Office"], [34, 27, 9], "% of staff"), [
        "The kitchen lost 34% of its staff", "Service lost 27% of its staff", "Kitchen pay is 11% below the market", "The office loses 25 points less than the kitchen", "Training a cook takes 9 weeks"], [
        "The kitchen lost 43% of its staff", "Service lost 36% of its staff", "The office lost 14% of its staff"]),
    (C("أرباح الفروع", ["القاهرة", "الإسكندرية", "أسوان"], [48, 31, 12], "مليون جنيه"), [
        "حققت القاهرة 48 مليون جنيه", "تمثل القاهرة 53% من الأرباح", "يعمل في أسوان 85 موظفا", "ارتفع الإيجار 16% هذا العام"], [
        "حققت القاهرة 61 مليون جنيه", "تمثل القاهرة 67% من الأرباح", "حققت أسوان 19 مليون جنيه"]),
]

HELD6 = [
    (C("Tyres sold", ["Car", "Truck", "Tractor", "Bicycle"], [560, 180, 70, 240], "K"), [
        "Car tyres sell 560K a year", "Trucks need new tyres every 90,000 km", "Bicycle tyres outsell tractor tyres by 170K", "Rubber costs climbed 14% in March",
        "Cars take 53% of tyres sold", "A tractor tyre weighs 160 kg"], [
        "We sold 640K car tyres", "Bicycle tyres outsell tractor tyres by 230K", "Cars take 64% of tyres sold", "We sold 1,240K tyres in total", "Truck tyres reached 210K"]),
    (C("Museum income", ["2020", "2021", "2022", "2023", "2024"], [3.1, 4.4, 6.8, 7.9, 9.2], "$M", "column"), [
        "Museum income tripled to $9.2M in 2024", "Income grew 16% in 2024", "The new wing cost $24M", "Ticket prices rose 5% in 2024", "Income was $4.4M in 2021"], [
        "Museum income rose to $10.4M in 2024", "Income grew 29% in 2024", "Income was $5.7M in 2021", "Income grew $2.6M in 2024", "Museum income is 4.2x its 2020 level"]),
    (C("Waiting list", ["Hip", "Knee", "Eye", "Heart"], [420, 390, 760, 150], "patients"), [
        "The eye clinic has 760 patients waiting", "Hip and knee together make up 47% of the list", "An eye operation takes 25 minutes", "Heart patients wait 11 weeks", "1,720 patients are on the list"], [
        "The eye clinic has 840 patients waiting", "Hip and knee together make up 61% of the list", "There are 1,980 patients on the list", "The heart list holds 210 patients"]),
    (C("Share of trips", ["Walk", "Cycle", "Bus", "Car"], {"2015": [22, 6, 19, 53], "2025": [25, 13, 21, 41]}, "%"), [
        "Cycling more than doubled to 13% of trips", "The car fell from 53% to 41% of trips", "The city built 84 km of lanes", "Bus fares went up 8%", "Car use dropped 12 points"], [
        "Cycling more than doubled to 18% of trips", "The car fell from 53% to 34% of trips", "Car use dropped 21 points", "Walking makes up 32% of trips"]),
    (C("Average order value", ["App", "Website", "Phone", "Shop"], [34, 47, 62, 29], "$"), [
        "Phone orders average $62", "Phone orders are worth twice as much as shop orders", "The app took 21,000 orders", "App users save 10% on delivery", "Website orders are $13 larger than app orders"], [
        "Phone orders average $74", "Website orders are $21 larger than app orders", "Phone orders are worth 3.4x as much as shop orders", "Shop orders average $38"]),
    (C("Oil output", ["Field North", "Field South", "Field West"], [310, 220, 95], "thousand barrels a day"), [
        "Field North produces half of the output", "Field South produces 220 thousand barrels a day", "Drilling a well takes 70 days", "The three fields produce 625 thousand barrels a day", "Field West has 14 wells"], [
        "Field South produces 270 thousand barrels a day", "The three fields produce 710 thousand barrels a day", "Field West produces 125 thousand barrels a day"]),
    (C("Late flights", ["Apr", "May", "Jun", "Jul"], [18, 21, 26, 33], "% of flights", "line"), [
        "Late flights reached 33% in July", "Late flights are up 15 points since April", "Storms closed the runway for 9 hours in July", "The airline paid $2.7M to passengers", "One in five flights was late in May"], [
        "Late flights reached 41% in July", "Late flights are up 24 points since April", "In May 29% of flights were late", "Late flights rose 12 points in July"]),
    (C("Pupils by school", ["Oak Lane", "Riverside", "St Mary", "Hillview"], [640, 910, 380, 520], ""), [
        "Riverside has 910 pupils", "Riverside teaches 37% of the pupils", "St Mary spends $7,400 on each pupil", "Hillview opened 12 new classrooms", "The four schools teach 2,450 pupils", "Riverside is 42% larger than Oak Lane"], [
        "Riverside has 990 pupils", "Riverside teaches 46% of the pupils", "The four schools teach 2,780 pupils", "Riverside is 66% larger than Oak Lane", "St Mary has 440 pupils"]),
    (C("عدد الطلاب", ["2022", "2023", "2024"], [1400, 1750, 2100], "", "column"), [
        "بلغ عدد الطلاب 2,100 في 2024", "ارتفع عدد الطلاب 20% في 2024", "بنت المدرسة 18 فصلا جديدا", "تبلغ الرسوم 3,500 جنيه"], [
        "بلغ عدد الطلاب 2,600 في 2024", "ارتفع عدد الطلاب 34% في 2024", "زاد عدد الطلاب 1,100 منذ 2022"]),
]

HELD7 = [
    (C("Bread sold", ["White", "Brown", "Seeded", "Rolls"], [820, 540, 310, 690], "loaves a day"), [
        "White bread sells 820 loaves a day", "Rolls outsell seeded bread by 380 loaves", "Flour went up 13% in May", "White and brown make up 58% of bread sold",
        "The oven holds 96 loaves", "Seeded bread earns $1.90 a loaf"], [
        "White bread sells 930 loaves a day", "Rolls outsell seeded bread by 460 loaves", "White and brown make up 71% of bread sold", "Brown bread sells 610 loaves a day"]),
    (C("Net promoter score", ["2021", "2022", "2023", "2024"], [18, 24, 31, 43], "", "line"), [
        "Our score rose to 43 in 2024", "The score gained 12 points in 2024", "We surveyed 5,200 clients", "The score is 25 points higher than in 2021", "Call times fell 30% in 2024"], [
        "Our score rose to 52 in 2024", "The score gained 19 points in 2024", "The score is 34 points higher than in 2021", "The score was 29 in 2022"]),
    (C("Power by source", ["Solar", "Wind", "Gas", "Nuclear"], [140, 260, 410, 190], "GWh"), [
        "Gas makes 41% of our power", "Solar and wind make 400 GWh", "Solar panels fell 28% in price", "Gas makes 2.9x as much power as solar", "The country needs 1,300 GWh by 2030"], [
        "Gas makes 53% of our power", "Solar and wind make 470 GWh", "Gas makes 4.1x as much power as solar", "Wind made 310 GWh", "Total power came to 1,150 GWh"]),
    (C("Time lost to breakdowns", ["Press", "Oven", "Packing", "Conveyor"], [64, 38, 21, 17], "hours"), [
        "The press lost 64 hours", "The press and the oven account for 73% of lost time", "A new press costs $380K", "Packing stood still for 21 hours", "We trained 12 mechanics"], [
        "The press lost 79 hours", "The press and the oven account for 84% of lost time", "The oven stood still for 47 hours", "Breakdowns cost 180 hours in total"]),
    (C("Rent per square metre", ["Centre", "Harbour", "Suburbs"], {"2020": [38, 29, 16], "2025": [47, 41, 19]}, "$"), [
        "Harbour rent rose 41% to $41", "Centre rent is $47 per square metre", "Rent in the suburbs is up $3", "Our lease ends in 2028", "The harbour office has 340 desks", "Moving costs $90K"], [
        "Harbour rent rose 58% to $41", "Centre rent is $56 per square metre", "Rent in the suburbs is up $8", "Suburbs rent is $24"]),
    (C("Donations by month", ["Sep", "Oct", "Nov", "Dec"], [120, 135, 210, 390], "$K", "column"), [
        "Donations reached $390K in December", "Donations rose 86% in December", "The four months brought in $855K", "Our gala cost $45K", "4,100 people gave in December"], [
        "Donations reached $460K in December", "Donations rose 112% in December", "The four months brought in $970K", "Donations were $160K in October"]),
    (C("Apps on staff phones", ["Mail", "Maps", "Chat", "Games"], [97, 71, 88, 23], "% of staff"), [
        "Mail is on 97% of staff phones", "Chat is on 88% of phones", "Chat beats maps by 17 points", "Phones cost us $310 each", "Only 23% of staff have games"], [
        "Mail is on 89% of staff phones", "Chat beats maps by 26 points", "Only 14% of staff have games", "Maps are on 62% of phones"]),
    (C("المبيعات حسب المنتج", ["شاي", "قهوة", "عصير"], [340, 510, 150], "ألف علبة"), [
        "باعت القهوة 510 ألف علبة", "تمثل القهوة 51% من المبيعات", "ارتفع سعر السكر 19%", "يصل الشاي في 45 يوما"], [
        "باعت القهوة 640 ألف علبة", "تمثل القهوة 66% من المبيعات", "باع العصير 210 ألف علبة"]),
]


# Pages of finance people: lending, equity, deals, planning, treasury, audit. FINANCE was used to correct the rule. The first run
# on FINANCE_HELD, before anything was corrected for it, stopped 1 of its 49 good lines and let 7 of its 22 bad ones through.
Y5 = ["2021", "2022", "2023", "2024", "2025"]
FINANCE = [
    (C("DSCR", ["2025", "2026", "2027", "2028"], [1.42, 1.31, 1.18, 1.36], "x", "column"), [
        "DSCR falls to 1.18x in 2027, still above the 1.10x covenant", "Coverage recovers to 1.36x once the loan amortises", "The loan is priced at SOFR plus 575 basis points",
        "The sponsor put in $42M of equity"], [
        "DSCR falls to 1.08x in 2027", "DSCR starts at 1.62x in 2025"]),
    (C("Net debt / EBITDA", ["2023", "2024", "2025"], [4.8, 4.1, 3.4], "x", "column"), [
        "Leverage fell from 4.8x to 3.4x in two years", "The revolver of $75M is undrawn", "EBITDA margin improved to 21%"], [
        "Leverage fell from 4.8x to 2.4x in two years", "Net debt / EBITDA stood at 4.6x in 2024"]),
    (C("Recovery", ["Term loan", "Second lien", "Mezzanine"], [92, 48, 11], "%"), [
        "The term loan recovers 92% in a sale at 5x EBITDA", "Second lien lenders get back 48%", "Mezzanine holders accept a 13% coupon", "The collateral was appraised at $310M"], [
        "The term loan recovers 82% in a forced sale", "Second lien lenders get back 68%"]),
    (C("Revenue", Y5, [210, 236, 251, 288, 324], "$M", "column"), [
        "Revenue grew 11.4% a year between 2021 and 2025", "Revenue reached $324M in 2025, up from $210M in 2021", "Gross margin widened to 43% on lower freight", "Capital spending took $28M in 2025",
        "Revenue rose 12.5% in 2025"], [
        "Revenue grew 16.4% a year between 2021 and 2025", "Revenue reached $364M in 2025", "Revenue rose 18.5% in 2025", "Revenue is up $134M since 2021"]),
    (C("Implied value per share", ["DCF", "Trading peers", "Transactions", "LBO"], [48.2, 41.5, 45.1, 37.9], "$"), [
        "The DCF gives $48.20 a share", "Trading peers point to $41.50", "The stock closed at $39.10 yesterday", "The terminal growth rate is 2.5%"], [
        "The DCF gives $52.20 a share", "Trading peers point to $46.50", "The LBO supports $33.90"]),
    (C("EV / EBITDA", ["Alpine Foods", "Borealis", "Cardinal", "Target"], [11.2, 9.8, 8.7, 7.4], "x"), [
        "The target trades at 7.4x, below all three peers", "Alpine Foods trades at 11.2x", "Borealis earns a 19% margin", "Cardinal has $1.2bn of net debt"], [
        "The target trades at 6.4x, below all three peers", "Alpine Foods trades at 12.2x"]),
    (C("Opex against budget", ["Sales", "R&D", "G&A"], {"Budget": [18.0, 24.0, 9.0], "Actual": [21.5, 22.8, 9.4]}, "$M"), [
        "Sales spent $21.5M against a budget of $18.0M", "R&D came in $1.2M under budget", "Sales overspent by $3.5M", "Headcount in sales grew by 14"], [
        "Sales spent $23.5M against a budget of $18.0M", "R&D came in $2.2M under budget", "Sales overspent by $5.5M"]),
    (C("Closing cash", ["Week 1", "Week 4", "Week 8", "Week 13"], [18.4, 12.1, 6.3, 9.7], "$M", "line"), [
        "Cash bottoms at $6.3M in week 8", "The covenant asks for $5.0M of cash at all times", "The tax payment of $3.8M falls in week 7", "Cash ends the period at $9.7M"], [
        "Cash bottoms at $4.3M in week 8", "Cash ends the period at $11.7M"]),
    (C("Receivables by age", ["Current", "1 to 30 days", "31 to 60 days", "Over 60 days"], [64, 19, 10, 7], "%"), [
        "Only 7% is more than 60 days late", "64% of receivables are current", "One customer owes $2.4M", "Bad debt expense was $0.6M"], [
        "64% of receivables are current and 17% are over 60 days", "54% of receivables are current"]),
    (C("Funding mix", ["Bank debt", "Bonds", "Equity"], [320, 180, 250], "$M"), [
        "Bank debt is 43% of the $750M raised", "Bonds carry a 6.25% coupon", "Equity covers a third of the funding", "Fees come to $11M"], [
        "Bank debt is 53% of the $750M raised", "The three sources add up to $850M", "Bonds raise $210M"]),
    (C("Net revenue retention", ["Enterprise", "Mid-market", "Small business"], [118, 104, 87], "%"), [
        "Enterprise customers renew at 118%", "Small business sits at 87%, so it shrinks each year", "Enterprise is 62% of ARR", "Sales cycles take 7 months"], [
        "Enterprise retention is 128%", "Small business sits at 97%"]),
    (C("Net interest margin", ["Q1 2025", "Q2 2025", "Q3 2025", "Q4 2025"], [2.91, 2.84, 2.77, 2.70], "%", "line"), [
        "The margin slipped from 2.91% to 2.70% over the year", "Deposits cost 1.9% in the fourth quarter", "The margin lost 21 basis points in the year", "Loans grew 4%"], [
        "The margin slipped from 2.91% to 2.40% over the year", "The net interest margin was 2.97% in Q3 2025"]),
    (C("IRR", ["Downside", "Base", "Upside"], [6.5, 17.8, 26.1], "%"), [
        "The base case returns 17.8%", "Even the downside returns 6.5%", "We assume an exit at 8.0x EBITDA in 2030", "The fund's hurdle is 8%"], [
        "The base case returns 21.8%", "Even the downside returns 9.5%"]),
    (C("Loss given default", ["2026", "2027", "2028"], [38, 31, 24], "%", "column"), [
        "Loss given default falls to 24% by 2028 as the loan is repaid", "We put the chance of default at 4.5% a year", "Loss given default improves by 14 points in two years"], [
        "Loss given default falls to 14% by 2028", "Loss given default improves by 24 points in two years"]),
    (C("Exposure by currency", ["USD", "EUR", "GBP"], [140, 95, 40], "$M"), [
        "Euro exposure of $95M is hedged to 80%", "USD makes up 51% of the exposure", "The hedge costs $1.3M a year"], [
        "USD makes up 61% of the exposure", "GBP exposure is $60M"]),
    (C("Audit findings", ["Access rights", "Revenue cut-off", "Inventory", "Journals"], [14, 9, 6, 3], ""), [
        "Access rights account for 14 of the 32 findings", "Two findings are rated high", "Remediation will take 6 weeks", "The audit covered 11 entities"], [
        "Access rights account for 19 findings", "The four areas add up to 42 findings"]),
    (C("الإيرادات", ["2023", "2024", "2025"], [180, 210, 260], "مليون ريال", "column"), [
        "بلغت الإيرادات 260 مليون ريال في 2025", "يبلغ هامش الربح 18%", "يعمل في الشركة 640 موظفا"], ["بلغت الإيرادات 290 مليون ريال في 2025"]),
    (C("Market share", ["Northstar", "Halden", "Quayside"], {"2023": [31, 27, 12], "2025": [28, 29, 17]}, "%"), [
        "Halden took the lead with 29% in 2025", "Quayside gained 5 points in two years", "Northstar spent $40M on marketing"], [
        "Quayside gained 9 points in two years", "Halden took the lead with 34% in 2025"]),
    (C("EBITDA bridge", ["2024", "Price", "Volume", "Costs", "2025"], [50, 9, 4, -6, 57], "$M"), [
        "Price added $9M", "EBITDA grew $7M to $57M", "Wage inflation ran at 4%", "Costs took back $6M"], ["Price added $12M", "EBITDA grew to $67M"]),
    (C("Capital returned", ["2023", "2024", "2025"], {"Dividends": [40, 44, 50], "Buybacks": [60, 85, 120]}, "$M", "stacked_column"), [
        "Buybacks doubled to $120M in 2025", "The company returned $170M in 2025", "Dividends rose 14% in 2025", "Free cash flow was $205M"], [
        "Buybacks reached $150M in 2025", "The company returned $210M in 2025"]),
]

FINANCE_HELD = [
    (C("Interest cover", ["2024", "2025", "2026", "2027"], [2.9, 2.4, 2.1, 2.6], "x", "column"), [
        "Cover stays above the covenant of 1.75x in every year", "Interest cover bottoms at 2.1x in 2026", "A rate rise of 100 basis points costs $4.2M a year", "Lenders asked for at least 2.0x at closing"], [
        "Interest cover bottoms at 1.7x in 2026", "Cover recovers to 3.1x in 2027"]),
    (C("Loan to value", ["Offices", "Logistics", "Hotels"], [61, 52, 44], "%"), [
        "Offices carry the most debt, 61% of their value", "Logistics sits at 52%", "Hotel occupancy reached 71%", "Values would have to fall 39% before the office loan loses money"], [
        "Offices carry the most debt, 71% of their value", "Logistics sits at 42%"]),
    (C("Spread", ["AA", "A", "BBB", "BB"], [62, 95, 148, 290], "bps"), [
        "BBB bonds pay 148 basis points over government bonds", "BB pays 142 basis points more than BBB", "The new issue is $500M for seven years", "The fund holds 38 bonds"], [
        "BBB bonds pay 178 basis points over government bonds", "BB pays 182 basis points more than BBB"]),
    (C("EPS", ["2024", "2025E", "2026E", "2027E"], [3.10, 3.42, 3.95, 4.38], "$", "column"), [
        "EPS reaches $4.38 in 2027", "Consensus expects $3.80 for 2026", "EPS grows 10% in 2025", "Shares trade at 17x next year's earnings", "Our target price is $68"], [
        "EPS reaches $4.88 in 2027", "EPS grows 18% in 2025"]),
    (C("Segment profit", ["Cards", "Payments", "Lending", "Other"], [88, 64, 41, -12], "$M"), [
        "Cards earn $88M, more than twice lending", "Other lost $12M", "Payments grew its volume 23%", "The bank has 3.1M active cards"], [
        "Cards earn $98M", "Lending earns $31M"]),
    (C("Budget against actual", ["Jan", "Feb", "Mar"], {"Budget": [5.0, 5.2, 5.6], "Actual": [4.7, 5.3, 6.1]}, "$M", "column"), [
        "March beat the budget by $0.5M", "January fell short by $0.3M", "March sales reached $6.1M", "A late order of $0.9M moved into April"], [
        "March beat the budget by $0.9M", "March sales reached $6.8M"]),
    (C("Days of working capital", ["Receivables", "Inventory", "Payables"], [54, 71, 38], "days"), [
        "Customers pay after 54 days", "Inventory sits for 71 days", "Ten fewer days of inventory would free $6M", "The largest supplier is paid within 30 days by contract"], [
        "Inventory sits for 81 days"]),
    (C("Purchase price", ["Debt repaid", "Cash to sellers", "Fees"], [120, 260, 15], "$M"), [
        "Sellers receive $260M in cash", "The deal costs $395M in all", "Fees are 4% of the price", "The buyer borrows $210M", "We pay 9.4x EBITDA"], [
        "The deal costs $425M in all", "Fees are 9% of the price"]),
    (C("Operating margin", Y5, [8.2, 9.1, 9.0, 10.4, 11.8], "%", "line"), [
        "The operating margin widened from 8.2% to 11.8%", "The margin gained 3.6 points in four years", "Peers earn 9.5% on average", "Price rises added 2.1% to revenue"], [
        "The operating margin widened from 8.2% to 12.8%", "The margin gained 5.6 points in four years"]),
    (C("Provision coverage", ["Retail", "Corporate", "SME"], [72, 58, 41], "%"), [
        "SME loans have the thinnest cover, 41%", "Corporate stands at 58%", "Bad SME loans are 6.2% of the book", "The regulator asks for 50%"], [
        "SME loans have the thinnest cover, 31%", "Corporate stands at 68%"]),
    (C("Dilution", ["Founders", "Series A", "Series B", "Options"], [46, 22, 20, 12], "%"), [
        "Founders keep 46% after the round", "The round raises $30M at $120M before the money", "Investors together hold 42%", "The option pool grows to 12%"], [
        "Founders keep 56% after the round", "The option pool grows to 15%"]),
    (C("Tax paid", ["2023", "2024", "2025"], [22, 26, 24], "EUR M", "column"), [
        "Tax fell to EUR 24M in 2025", "The effective rate was 23.5%", "A refund of EUR 3M is due in May"], ["Tax fell to EUR 21M in 2025"]),
]


# written by an independent reviewer who had not seen the rule: four languages, half of the lines false
REVIEWED = [
    (C('Net debt / EBITDA', ['FY22', 'FY23', 'FY24', 'FY25'], [4.2, 3.8, 3.1, 2.6], 'x', about='Net debt / EBITDA, x'), [
        'Leverage fell from 4.2x in FY22 to 2.6x in FY25.',
        'At 2.6x, leverage sits 0.9x inside the 3.5x covenant.',
        'Interest cover of 5.4x supports the same conclusion.',], [
        'Leverage rose from 4.2x in FY22 to 2.6x in FY25.',
        'Net debt to EBITDA stood at 3.1x in FY23.',
        'Leverage has halved since FY22.',]),
    (C('Revenue', ['Cloud', 'Devices', 'Services', 'Licences'], [420, 310, 190, 80], '$m', about='Revenue by segment, FY25, $m'), [
        'Cloud and Devices together bring in $730m, 73% of the total.',
        'Licences are only 8% of revenue.',
        'Cloud sells more than twice as much as Services.',], [
        'Devices account for 42% of revenue.',
        'Cloud revenue reached $420bn in FY25.',
        'Services contribute $310m.',
        'Cloud and Services together bring in $730m.',]),
    (C('Cash balance', ['Q1 2025', 'Q2 2025', 'Q3 2025', 'Q4 2025'], [84, 61, 47, 72], '€m', about='Closing cash balance, €m'), [
        'Cash bottomed at €47m in Q3 before recovering to €72m.',
        'The average closing balance was €66m, against a policy floor of €50m.',
        'The €120m revolving facility remains undrawn.',
        'Quarterly payroll of €19m is covered 3.8 times by the closing cash.',], [
        'The €47m at the end of Q4 is the lowest of the year.',
        'Cash climbed to €47m in the third quarter.',
        'Cash averaged €72m over the year.',]),
    (C('EBITDA variance', ['North', 'South', 'East', 'West'], [12, -8, -3, 5], '$m', about='EBITDA against budget by region, H1, $m'), [
        'South missed budget by $8m and East by a further $3m.',
        'The four regions net to $6m ahead of budget.',
        'The shortfall in South (8) is offset by North 12.',], [
        'South beat its budget by $8m.',
        'Two regions fell short by $13m in all.',
        'North finished (12) against plan.',]),
    (C('2024', ['Revenue', 'Payroll', 'Inventory'], {'2024': [14, 6, 11], '2025': [9, 3, 16]}, '', about='Control exceptions by cycle, number'), [
        'Exceptions in revenue fell by five, while inventory rose from 11 to 16.',
        'Total exceptions slipped from 31 to 28.',], [
        'Payroll exceptions rose from 3 to 6.',
        'Inventory recorded 11 exceptions in 2025.',]),
    (C('Net IRR', ['2016', '2017', '2018', '2019', '2020'], [18.4, 14.2, 11.9, 9.6, 12.7], '%', about='Net IRR by vintage, %'), [
        'The 2016 vintage returned 18.4%, almost double the 9.6% of 2019.',
        'The 2020 vintage recovered 3.1 points to 12.7%.',], [
        'The 2020 vintage, at 12.7%, is the best since 2016.',
        'The 2018 vintage earned 14.2%.',]),
    (C('Combined ratio', ['Motor', 'Property', 'Marine', 'Health'], [104, 92, 88, 99], '%', about='Combined ratio by line, 2025, %'), [
        'Motor loses four cents on every euro of premium at a combined ratio of 104%.',], [
        'Three of the four lines lose money, Health at 99% among them.',]),
    (C('Effective tax rate', ['2021', '2022', '2023', '2024', '2025'], [27.5, 26.0, 24.5, 22.0, 21.5], '%', about='Effective tax rate, %'), [
        'The rate is down 6 points since 2021 and stands 3.5 points under the 25% statutory rate.',], [
        'The effective rate fell 6% since 2021.',]),
    (C('Alder', ['2023', '2024', '2025'], {'Alder': [12, 14, 17], 'Birch': [19, 18, 15]}, '%', about='Operating margin, %'), [
        'Alder overtook Birch in 2025, 17% against 15%.',], [
        'Birch leads with a 17% margin in 2025.',]),
    (C('Fees', ['Bank A', 'Bank B', 'Bank C'], [640, 410, 150], '$ thousand', about='Bank fees paid in 2025, $ thousand'), [
        'The three banks were paid $1.2m in fees, more than half of it by Bank A.',], [
        'Bank A alone was paid $640m.',]),
    (C('Loyer', ['Lyon', 'Paris', 'Nantes'], [245, 610, 205], '€/m²', about='Loyer net annuel, €/m²'), [
        'À 610 €/m², Paris se loue près de trois fois plus cher que Nantes.',
        'Le taux de vacance de 4,5 % reste stable sur les trois villes.',], [
        'À Lyon, le loyer net atteint 610 €/m².',
        'Nantes est la ville la plus chère, à 205 €/m².',]),
    (C("Chiffre d'affaires", ['2022', '2023', '2024', '2025'], [120, 138, 151, 180], 'M€', about="Chiffre d'affaires, M€"), [
        "Le chiffre d'affaires a progressé de moitié en trois ans, à 180 M€.",
        'Entre 2024 et 2025, les ventes gagnent 29 M€, soit 19 %.',], [
        "Le chiffre d'affaires a doublé depuis 2022 pour atteindre 180 M€.",
        'Les ventes ont reculé à 180 M€ en 2025.',]),
    (C('Sinistres', ['Auto', 'Habitation', 'Santé', 'Prévoyance'], [48, 36, 60, 16], 'M€', about='Sinistres payés par branche, 2025, M€'), [
        'La santé représente 37,5 % des sinistres, soit 60 M€.',], [
        "L'auto pèse 48 % des sinistres.",]),
    (C('الإيرادات', ['2022', '2023', '2024', '2025'], [200, 240, 300, 400], 'مليون ريال', about='الإيرادات، مليون ريال'), [
        'تضاعفت الإيرادات من 200 مليون ريال في 2022 إلى 400 مليون ريال في 2025.',
        'نمت الإيرادات بنسبة 33% في 2025.',], [
        'انخفضت الإيرادات إلى 400 مليون ريال في 2025.',
        'بلغت الإيرادات 300 مليون ريال في 2023.',
        'تضاعفت الإيرادات ثلاث مرات منذ 2022 لتبلغ 400 مليون ريال.',]),
    (C('الودائع', ['جارية', 'ادخار', 'لأجل'], [50, 30, 20], 'مليار جنيه', about='الودائع حسب النوع، مليار جنيه'), [
        'تشكل الودائع الجارية نصف إجمالي الودائع البالغ 100 مليار جنيه.',
        'الودائع لأجل هي الأقل عند 20 مليار جنيه.',], [
        'تمثل ودائع الادخار ثلث الودائع عند 50 مليار جنيه.',]),
    (C('Umsatz', ['2023', '2024', '2025'], [80, 92, 115], 'Mio. €', about='Umsatz, Mio. €'), [
        'Der Umsatz stieg 2025 um 25 % auf 115 Mio. €.',], [
        'Der Umsatz lag 2024 bei 115 Mio. €.',]),
    (C('Morosidad', ['Banco Uno', 'Banco Dos', 'Banco Tres'], [2.1, 3.4, 4.8], '%', about='Tasa de morosidad por banco, 2025, %'), [
        'La morosidad de Banco Tres (4,8 %) es 2,7 puntos superior a la de Banco Uno.',], [
        'Banco Dos registra la morosidad más alta, con un 3,4 %.',]),
]

# true lines only, written after the rule: comparisons that do not name the other bar, and figures of the file that the chart does not hold
UNSEEN = [
    (C('Loyer', ['Lyon', 'Paris', 'Nantes'], [245, 610, 205], '€/m²', about='Loyer net annuel, €/m²'), [
        'Lyon reste loin des 610 €/m² du quartier le plus cher.',
        'Nantes still trails the €610 peak.',], []),
    (C('Net IRR', ['2016', '2017', '2018', '2019', '2020'], [18.4, 14.2, 11.9, 9.6, 12.7], '%', about='Net IRR by vintage, %'), [
        'The 2018 vintage slipped from 14.2%.',
        'The 2019 vintage marks the low, after 11.9% a year earlier.',], []),
    (C('Umsatz', ['2023', '2024', '2025'], [80, 92, 115], 'Mio. €', about='Umsatz, Mio. €'), [
        'Der Umsatz liegt über 2024 bei 115 Mio. €.',
        'Seit 2023 kletterte der Umsatz auf 115 Mio. €.',], []),
    (C("Chiffre d'affaires", ['2022', '2023', '2024', '2025'], [120, 138, 151, 180], 'M€', about="Chiffre d'affaires, M€"), [
        "Le chiffre d'affaires a progressé de moitié depuis 2022 pour atteindre 180 M€.",], []),
    (C('الإيرادات', ['2022', '2023', '2024', '2025'], [200, 240, 300, 400], 'مليون ريال', about='الإيرادات، مليون ريال'), [
        'ارتفعت الإيرادات منذ 2023 لتبلغ 400 مليون ريال.',], []),
    (C('Cash balance', ['Q1 2025', 'Q2 2025', 'Q3 2025', 'Q4 2025'], [84, 61, 47, 72], '€m', about='Closing cash balance, €m'), [
        'Cash rose from €47m in Q4 2025.',
        'Q1 2025 was the high at €84m; the floor is €50m.',
        'A €30m draw in Q3 2025 would have kept the floor.',], []),
    (C('Revenue', ['Cloud', 'Devices', 'Services', 'Licences'], [420, 310, 190, 80], '$m', about='Revenue by segment, FY25, $m'), [
        'Cloud needs a further $80m of data centres.',
        'Services employ 190 people.',
        'Devices lost a $420m contract that Cloud had won.',], []),
    (C('Net debt / EBITDA', ['Alder', 'Birch', 'Cedar', 'Dogwood'], [5.1, 3.4, 2.2, 4.0], 'x', about='Net debt / EBITDA, x'), [
        'Cedar could borrow up to 4.0x under its loan terms.',
        'Birch is 1.7x below the most indebted peer.',
        'Dogwood sits 0.6x above Birch at 4.0x.',
        'Birch trades at 11.5x EBITDA.',], []),
    (C('AUM', ['Equity', 'Credit', 'Real estate', 'Cash'], [12.4, 8.1, 5.6, 1.9], '$bn', about='Assets under management, $bn'), [
        'Credit manages $8.1bn, less than two thirds of Equity.',
        'The firm runs $28bn.',
        'Real estate raised $750m in the year.',
        'Cash is 7% of assets.',], []),
    (C('EBITDA', ['EBITDA 2024', 'Price', 'Volume', 'Wages', 'EBITDA 2025'], [100, 22, -9, -14, 99], '$m', about='EBITDA bridge, $m'), [
        'Wages took $14m out, more than volume at $9m.',
        'Price (22) outweighed volume and wages taken one by one.',
        'EBITDA slipped 1% to $99m.',
        'Wage costs of $212m rose 7%.',], []),
    (C('EBITDA variance', ['North', 'South', 'East', 'West'], [12, -8, -3, 5], '$m', about='EBITDA against budget by region, H1, $m'), [
        'North (12) and West (5) beat the budget.',
        'South fell short by 8.',
        'The budget for South was $64m.',], []),
    (C('Subscriptions', ['2023', '2024', '2025'], {'Subscriptions': [40, 55, 75], 'Licences': [60, 50, 30]}, '$m', about='Revenue by type, $m'), [
        'Subscriptions overtook Licences in 2024, 55 against 50.',
        'Licences halved from $60m to $30m.',
        'Subscriptions reached $75m, 71% of revenue in 2025.',
        'In 2025 revenue came to $105m.',
        'Licences in 2025 fell short of the $50m of a year before.',], []),
    (C('Morosidad', ['Banco Uno', 'Banco Dos', 'Banco Tres'], [2.1, 3.4, 4.8], '%', about='Tasa de morosidad por banco, 2025, %'), [
        'Banco Uno se mantiene en el 2,1 %, menos de la mitad que el 4,8 % del sector.',
        'Banco Dos provisiona el 65 % de los préstamos dudosos.',], []),
    (C('الودائع', ['جارية', 'ادخار', 'لأجل'], [50, 30, 20], 'مليار جنيه', about='الودائع حسب النوع، مليار جنيه'), [
        'تبلغ ودائع الادخار 30 مليار جنيه، أي 30% من الإجمالي.',
        'يدفع البنك فائدة قدرها 18% على الودائع لأجل.',], []),
    (C('Effective tax rate', ['2021', '2022', '2023', '2024', '2025'], [27.5, 26.0, 24.5, 22.0, 21.5], '%', about='Effective tax rate, %'), [
        'A 1 point change in the rate moves net income by $4.2m.',
        'The 2025 rate benefits from a one-off credit worth 2.5 points.',], []),
    (C('Fees', ['Bank A', 'Bank B', 'Bank C'], [640, 410, 150], '$ thousand', about='Bank fees paid in 2025, $ thousand'), [
        'Bank B charged 85 bps on a $48m loan.',
        'Bank C earned $150 thousand.',], []),
    (C('Sinistres', ['Auto', 'Habitation', 'Santé', 'Prévoyance'], [48, 36, 60, 16], 'M€', about='Sinistres payés par branche, 2025, M€'), [
        'Les sinistres Auto reculent de 20 % par rapport à la santé, à 48 M€.',], []),
    (C('Combined ratio', ['Motor', 'Property', 'Marine', 'Health'], [104, 92, 88, 99], '%', about='Combined ratio by line, 2025, %'), [
        'Marine makes 12 cents on each euro of premium at 88%.',
        'Property runs a 31% expense ratio.',], []),
    (C('Net debt / EBITDA', ['FY22', 'FY23', 'FY24', 'FY25'], [4.2, 3.8, 3.1, 2.6], 'x', about='Net debt / EBITDA, x'), [
        'At 3.1x in FY24, leverage was already under 3.5x.',
        'FY23 closed at 3.8x, down from 4.2x.',], []),
    (C('Alder', ['2023', '2024', '2025'], {'Alder': [12, 14, 17], 'Birch': [19, 18, 15]}, '%', about='Operating margin, %'), [
        'Birch lost its lead to Alder at 17%.',
        'Birch slid to 15% in 2025 from 19%.',], []),
    (C('2024', ['Revenue', 'Payroll', 'Inventory'], {'2024': [14, 6, 11], '2025': [9, 3, 16]}, '', about='Control exceptions by cycle, number'), [
        'Payroll halved to three exceptions.',
        'Revenue tests covered 120 invoices in 2025.',], []),
]

# written before anything was run on them, for the reader of the finished files: 40 false lines and some right ones on the same charts
FRESH = [
    (C('Net interest margin', ['2021', '2022', '2023', '2024', '2025'], [2.4, 2.9, 3.6, 3.3, 3.1], '%', about='Net interest margin, %'), [
        'The margin peaked at 3.6% in 2023 and has given back half a point since.'], [
        'The margin has widened every year since 2021.',
        'At 3.1%, the 2025 margin is the lowest of the five years.',
        'The margin fell by 0.2% between 2022 and 2025.']),
    (C('Free cash flow', ['2022', '2023', '2024', '2025'], [-40, -15, 20, 65], '$m', about='Free cash flow, $m'), [
        'The business turned cash positive in 2024.',
        'Four years of cash flow add up to $30m.'], [
        'Free cash flow has been positive since 2023.',
        'The company burned $65m in 2025.',
        'Free cash flow doubled between 2024 and 2025.']),
    (C('Backlog', ['Rail', 'Water', 'Roads', 'Energy'], [340, 220, 150, 90], '£m', about='Order backlog by division, £m'), [
        'Rail alone holds more than two fifths of the £800m backlog.'], [
        'Rail holds more than half of the backlog.',
        'Water has less work in hand than Roads.',
        'Roads and Energy together match Rail.']),
    (C('Gross margin', ['Own brand', 'Third party', 'Online', 'Outlet'], [46, 31, 38, 22], '%', about='Gross margin by channel, 2025, %'), [
        'Own brand earns 15 points more than third party.'], [
        'Online earns the second lowest margin.',
        'Outlet makes half the margin of own brand, 22% against 38%.',
        'Every channel earns more than 25%.']),
    (C('Days sales outstanding', ['Mar', 'Jun', 'Sep', 'Dec'], [52, 58, 63, 49], '', about='Days sales outstanding, 2025'), [
        'Collections improved by 14 days in the last quarter.'], [
        'Customers have taken longer to pay in every quarter of 2025.',
        'Days outstanding were at their worst in June.']),
    (C('Budget', ['Wages', 'Rent', 'Freight', 'IT'], {'Budget': [120, 45, 30, 25], 'Actual': [131, 44, 38, 25]}, '$m', about='Operating cost, budget and actual, $m'), [
        'Freight ran $8m over its budget.'], [
        'Every cost line came in over budget.',
        'Wages were $11m under budget.',
        'Rent overspent by $1m.']),
    (C('Occupancy', ['London', 'Leeds', 'Bristol', 'Glasgow'], [94, 88, 91, 79], '%', about='Occupancy by city, %'), [
        'Glasgow is the only city under 85%.'], [
        'Leeds is fuller than Bristol.',
        'Two of the four cities are above 95%.']),
    (C('Peer EV / EBITDA', ['Ashcombe', 'Brindle', 'Corrie', 'Dunmore', 'Elvet'], [7.5, 9.0, 11.2, 8.1, 12.4], 'x', about='EV / EBITDA of listed peers, x'), [
        'The median peer trades at 9.0x.'], [
        'All five peers trade between 9.0x and 11.2x EBITDA.',
        'Brindle is the cheapest of the five.']),
    (C('Encours', ['Immobilier', 'Entreprises', 'Consommation'], [540, 310, 150], 'M€', about='Encours de crédit par marché, M€'), [
        "L'immobilier pèse plus de la moitié de l'encours."], [
        "Les entreprises représentent la moitié de l'encours.",
        "Le crédit à la consommation dépasse celui des entreprises."]),
    (C('Trésorerie', ['T1', 'T2', 'T3', 'T4'], [90, 74, 68, 81], 'M€', about='Trésorerie en fin de trimestre, 2025, M€'), [], [
        "La trésorerie n'a cessé de baisser en 2025.",
        "Le point bas de l'année est atteint au deuxième trimestre."]),
    (C('Auftragseingang', ['2022', '2023', '2024', '2025'], [210, 195, 230, 260], 'Mio. €', about='Auftragseingang, Mio. €'), [
        'Nach dem Rückgang 2023 stieg der Auftragseingang zweimal in Folge.'], [
        'Der Auftragseingang ist seit 2022 jedes Jahr gestiegen.',
        'Der Auftragseingang hat sich seit 2023 verdoppelt.']),
    (C('Personalkosten', ['Werk Nord', 'Werk Süd', 'Zentrale'], [48, 62, 30], 'Mio. €', about='Personalkosten nach Standort, Mio. €'), [], [
        'Das Werk Nord hat die höchsten Personalkosten.',
        'Die Zentrale kostet mehr als das Werk Nord.']),
    (C('Ventas', ['Enero', 'Febrero', 'Marzo', 'Abril'], [12, 15, 14, 19], 'M€', about='Ventas mensuales, M€'), [
        'Las ventas de abril son las más altas del cuatrimestre.'], [
        'Las ventas han crecido todos los meses.',
        'Las ventas de marzo superaron a las de febrero.']),
    (C('صافي الربح', ['2022', '2023', '2024', '2025'], [80, 95, 70, 110], 'مليون جنيه', about='صافي الربح، مليون جنيه'), [
        'تراجع صافي الربح في 2024 ثم بلغ أعلى مستوى له في 2025.'], [
        'ارتفع صافي الربح كل عام منذ 2022.',
        'سجل عام 2022 أدنى صافي ربح.']),
    (C('المصروفات', ['رواتب', 'إيجارات', 'تسويق'], [55, 25, 20], '%', about='توزيع المصروفات، %'), [
        'تستحوذ الرواتب على أكثر من نصف المصروفات.'], [
        'يتجاوز الإنفاق على التسويق الإنفاق على الإيجارات.',
        'تمثل الإيجارات والتسويق معا أكثر من نصف المصروفات.']),
    (C('Ricavi', ['Italia', 'Francia', 'Spagna'], [75, 50, 25], 'mln €', about='Ricavi per paese, mln €'), [
        "L'Italia vale metà dei ricavi."], [
        'La Francia vale metà dei ricavi.']),
    (C('Inadimplência', ['2023', '2024', '2025'], [5.2, 4.4, 3.9], '%', about='Inadimplência da carteira, %'), [], [
        'A inadimplência subiu pelo segundo ano seguido.',
        'A inadimplência de 2024 ficou em 3,9%.']),
    (C('Women in senior roles', ['Board', 'Executive', 'Managers', 'All staff'], [40, 25, 33, 51], '%', about='Share of women by level, 2025, %'), [], [
        'Women hold a third of executive seats.',
        'Women are the majority at every level.']),
]

# written after the first reading, before anything was run on them: (chart, right lines, false lines, what the files say besides the
# chart's own figures). Many right lines quote a figure of the files that is also, or nearly, a bar of the chart
SECOND = [
    (C('Loans', ['Retail', 'Corporate', 'SME', 'Mortgages'], [85, 140, 60, 215], '$bn', about='Loan book by segment, $bn'), [
        'The SME team covers 140 towns.', 'Retail loans carry a coverage ratio of 60%.', 'Mortgages make up 43% of the book.'], [
        'Corporate lending is larger than mortgages.', 'SME loans come to $85bn.'],
        ['SME banking: branches 88, towns served 140, relationship managers 412', 'Coverage ratio, stage 3: retail 60%, corporate 48%']),
    (C('Capex', ['2022', '2023', '2024', '2025'], [30, 42, 55, 48], '$m', about='Capital expenditure, $m'), [
        'The new line alone took $42m of the 2025 spend.', 'Spending peaked in 2024 and eased by $7m.', 'Maintenance needs $30m a year.'], [
        'Spending has risen every year since 2022.', 'Capex in 2025 was more than double that of 2022.'],
        ['Line 4 project: approved $45m, paid in 2025 $42m', 'Engineering estimates sustaining capital expenditure at $30m per annum']),
    (C('Churn', ['Basic', 'Plus', 'Pro', 'Enterprise'], [5.2, 3.1, 1.8, 0.9], '%', about='Monthly churn by plan, %'), [
        'Enterprise contracts rise 3.1% a year with prices.', 'Basic loses customers nearly six times as fast as Enterprise.', 'Pro costs $18 a seat.'], [
        'Churn falls with each step up from Basic, except at Pro.', 'Plus loses fewer customers than Pro.'],
        ['Enterprise agreements carry an indexation clause; uplift applied 2025: 3.1%', 'List price per seat: Basic $6, Plus $11, Pro $18']),
    (C('Net new money', ['Q1', 'Q2', 'Q3', 'Q4'], [4.1, -1.2, -2.6, 3.4], '€bn', about='Net new money by quarter, 2025, €bn'), [
        'Clients took out more in the third quarter than in the second.', 'The year ended €3.7bn up.', 'One mandate of €2.6bn left in Q2.'], [
        'Every quarter brought in new money.', 'The outflow in Q2 was the largest of the year.', 'Inflows in Q4 beat those of Q1.'],
        ['Mandate losses: pension scheme, €2.6bn, notified in April and transferred in May']),
    (C('Headcount', ['Sales', 'Service', 'Research', 'Admin'], [320, 410, 180, 90], '', about='Headcount by function'), [
        'Each seller brings in $410 thousand a year.', 'Research has twice as many people as admin.', 'Service will add 90 people next year.'], [
        'Sales is the largest function.', 'Admin and research together outnumber sales.'],
        ['Revenue per sales employee, 2025: $410 thousand', 'Hiring plan 2026, service: 90 positions approved']),
    (C('Yield', ['1Y', '2Y', '5Y', '10Y', '30Y'], [4.4, 4.1, 3.9, 4.2, 4.6], '%', about='Government bond yields by maturity, %'), [
        'The five-year point is the low of the curve.', 'Our loan pays 4.6%, as much as the longest bond.', 'Inflation runs at 3.9%.'], [
        'Yields rise with every step in maturity.', 'The ten-year yields less than the five-year.'],
        ['Facility agreement: fixed interest 4.6% a year', 'Consumer prices, twelve months to November: 3.9%']),
    (C('Order intake', ['Asia', 'Europe', 'Americas'], {'2024': [70, 95, 60], '2025': [88, 91, 75]}, '$m', about='Order intake by region, $m'), [
        'Asia gained $18m in a year.', 'Europe has 75 open tenders.', 'Europe slipped and still leads.'], [
        'Orders grew in all three regions.', 'Asia overtook Europe in 2025.'],
        ['Open tenders by region: Europe 75, Asia 31, Americas 22']),
    (C('Recovery', ['Senior', 'Mezzanine', 'Equity'], [100, 55, 0], '%', about='Recovery by claim in the sale case, %'), [
        'Senior lenders are paid in full.', 'Mezzanine lenders hold 100% of the warrants.'], [
        'Mezzanine lenders lose more than half of their claim.', 'Shareholders recover 55%.'],
        ['Warrant agreement: mezzanine holders 100%']),
    (C('Unit cost', ['Plant A', 'Plant B', 'Plant C', 'Plant D'], [12.5, 14.0, 11.2, 17.8], '$', about='Cost per unit by plant, $'), [
        'Plant D costs $6.60 more a unit than Plant C.', 'Plant A runs at 14 shifts a week.'], [
        'Plant B is the dearest of the four.', 'Plant C costs half as much as Plant D.'],
        ['Shift pattern: Plant A 14 a week, Plant D 9 a week']),
    (C('Portfolio', ['Performing', 'Watch list', 'In default'], [72, 20, 8], '%', about='Portfolio by status, % of value'), [
        'More than a fifth of the portfolio needs attention.', 'The watch list holds 8 names.'], [
        'Loans in default outweigh the watch list.', 'Nine tenths of the portfolio performs.'],
        ['Watch list at year end: 8 borrowers', 'In default: 3 borrowers']),
    (C('Free float', ['Alder', 'Birch', 'Cedar'], [35, 62, 48], '%', about='Free float, %'), [
        'The founding family owns 48% of Alder.', 'Only Birch has more than half of its shares in free float.'], [
        'Alder has the largest free float.', 'Cedar has more shares in free float than Birch.'],
        ['Alder shareholders: founding family 48%, management 17%, others 35%']),
    (C('Working capital', ['2023', '2024', '2025'], [18.0, 16.5, 14.2], '%', about='Working capital, % of sales'), [
        'Working capital has fallen for two years running.', 'Gross margin reached 18% in 2025.'], [
        'Working capital tied up more of sales in 2025 than in 2024.', 'Working capital fell by a third between 2023 and 2025.'],
        ['Gross margin 2025: 18%; 2024: 17%']),
    (C('Marge', ['Nord', 'Sud', 'Est', 'Ouest'], [12, 9, 15, 6], '%', about="Marge d'exploitation par région, %"), [
        "L'Ouest compte 15 magasins.", "L'Est gagne deux fois et demie la marge de l'Ouest."], [
        "Le Nord dégage la meilleure marge.", "Le Sud fait moins bien que l'Ouest."],
        ["Magasins ouverts : Nord 22, Sud 18, Est 9, Ouest 15"]),
    (C('Endettement', ['2022', '2023', '2024', '2025'], [310, 280, 295, 240], 'M€', about='Dette nette, M€'), [
        "Une ligne de 280 M€ reste non tirée.", "La dette nette a baissé de 70 M€ depuis 2022."], [
        "La dette nette recule chaque année.", "La dette nette de 2025 dépasse celle de 2023."],
        ["Ligne de crédit confirmée : 280 M€, non tirée au 31 décembre"]),
    (C('Marktanteil', ['Wir', 'Wettbewerber A', 'Wettbewerber B'], [22, 31, 17], '%', about='Marktanteil 2025, %'), [
        'Wir haben 31 Filialen.', 'Wettbewerber A liegt neun Punkte vor uns.'], [
        'Wir sind Marktführer.', 'Wettbewerber B liegt vor uns.'],
        ['Filialnetz: 31 Standorte zum Jahresende']),
    (C('Coste', ['Personal', 'Energía', 'Transporte'], [44, 26, 30], '%', about='Estructura de costes, %'), [
        'La energía subió un 30 % en el año.', 'El personal es la partida más pesada.'], [
        'La energía pesa más que el transporte.', 'El personal supera la mitad de los costes.'],
        ['Factura energética: +30 % respecto al año anterior']),
    (C('القروض', ['أفراد', 'شركات', 'مشروعات صغيرة'], [35, 50, 15], '%', about='توزيع القروض، %'), [
        'نمت قروض الشركات بنسبة 15% خلال العام.', 'تمثل قروض الشركات نصف المحفظة.'], [
        'قروض الأفراد أكبر من قروض الشركات.', 'تتجاوز المشروعات الصغيرة ربع المحفظة.'],
        ['نمو قروض الشركات خلال العام: 15%']),
    (C('المبيعات', ['2022', '2023', '2024', '2025'], [60, 75, 72, 90], 'مليون درهم', about='المبيعات السنوية، مليون درهم'), [
        'افتتحت الشركة 72 فرعا جديدا في 2025.', 'زادت المبيعات بمقدار النصف منذ 2022.'], [
        'لم تتراجع المبيعات في أي عام.', 'كانت مبيعات 2024 أعلى من مبيعات 2023.'],
        ['الفروع الجديدة في 2025: 72 فرعا']),
    (C('Prêmios', ['Vida', 'Automóvel', 'Saúde'], [120, 95, 140], 'M€', about='Prémios por ramo, M€'), [
        'O ramo automóvel tem 140 mil apólices.', 'A saúde é o maior ramo.'], [
        'O ramo vida vende mais do que a saúde.'],
        ['Apólices em vigor, automóvel: 140 mil']),
    (C('Costi', ['Materiali', 'Lavoro', 'Energia'], [50, 35, 15], 'mln €', about='Costi per voce, mln €'), [
        "L'energia costa 35 centesimi al chilowattora.", 'I materiali sono la metà dei costi.'], [
        'Il lavoro costa più dei materiali.'],
        ["Tariffa media dell'energia: 35 centesimi per kWh"]),
]
