"""Hand-written held-out test set. NOT produced by the training templates (nlu/data_gen.py)."""

TEST = [
    # add_expense
    ("Spent RM9.80 on nasi campur just now", "add_expense"),
    ("grab to kl sentral cost me 23", "add_expense"),
    ("aku beli buku rm45 kat bookstore", "add_expense"),
    ("paid 15 ringgit for printing my assignment", "add_expense"),
    ("tadi minum teh ais 2.50", "add_expense"),
    ("bayar bil wifi rm39", "add_expense"),
    ("bought a shirt for 55", "add_expense"),
    ("netflix rm17 this month", "add_expense"),
    ("kena bayar parking rm4 semalam", "add_expense"),
    ("dinner with friends came to RM28", "add_expense"),
    # add_income
    ("my mom sent me RM400 for this month", "add_income"),
    ("allowance rm300 masuk dah", "add_income"),
    ("got my ptptn money 1500", "add_income"),
    ("dapat upah tutor rm80", "add_income"),
    ("received rm250 from part-time job", "add_income"),
    ("abah bagi duit belanja rm100", "add_income"),
    # set_limit
    ("please set food limit to rm300", "set_limit"),
    ("nak letak had bajet makan rm250 sebulan", "set_limit"),
    ("i do not want to spend more than 80 on entertainment", "set_limit"),
    ("monthly budget rm900", "set_limit"),
    # check_balance
    ("how much money do i still have", "check_balance"),
    ("baki aku tinggal berapa ya", "check_balance"),
    ("am i still within my food budget", "check_balance"),
    ("lagi berapa boleh guna untuk transport", "check_balance"),
    ("what's left for this week", "check_balance"),
    # summary
    ("can i see a report of my expenses this month", "summary"),
    ("tunjuk summary belanja minggu ni", "summary"),
    ("where is most of my money going", "summary"),
    ("total spending so far", "summary"),
    # advice
    ("how to save money as a student", "advice"),
    ("boleh bagi tips jimat tak", "advice"),
    ("do you think i overspend", "advice"),
    ("aku rasa aku terlalu boros, tolong nasihat", "advice"),
    # forecast
    ("is my money enough until month end", "forecast"),
    ("cukup ke duit aku sampai akhir bulan", "forecast"),
    ("predict if i will go broke", "forecast"),
    ("how long will my balance last", "forecast"),
    # set_goal
    ("i'm saving up rm3000 for a new laptop in 8 months", "set_goal"),
    ("nak kumpul rm1500 untuk trip dalam 5 bulan", "set_goal"),
    ("create a goal to save 800 for a phone", "set_goal"),
    # what_if
    ("what happens if i reduce food spending by 25%", "what_if"),
    ("kalau aku kurangkan makan luar 3 kali seminggu berapa boleh jimat", "what_if"),
    ("how much would i save if i skip grab twice a week", "what_if"),
    # split_bill
    ("split rm90 with 2 friends", "split_bill"),
    ("bil rm120 kita 5 orang, seorang bayar berapa", "split_bill"),
    ("we have a bill of 75, three of us, how much each", "split_bill"),
    # find_food
    ("any cheap place to eat nearby", "find_food"),
    ("tempat makan murah dekat kampus ada tak", "find_food"),
    ("where should i have lunch with my remaining budget", "find_food"),
    # aid_help
    ("i really need financial help this month", "aid_help"),
    ("ada tak bantuan kewangan untuk student yang susah", "aid_help"),
    ("my money is finished and i cannot afford food", "aid_help"),
    # reminder
    ("remind me to pay hostel fees on 20 dec", "reminder"),
    ("ingatkan aku bayar yuran esok", "reminder"),
    ("set a reminder for loan payment 5 january", "reminder"),
    # undo
    ("undo the last one", "undo"),
    ("padam transaksi terakhir tu", "undo"),
    ("that was a mistake, remove it", "undo"),
    # greet
    ("hello there", "greet"),
    ("assalamualaikum bot", "greet"),
    ("hi good evening", "greet"),
    # help
    ("what are you able to do", "help"),
    ("macam mana nak guna chatbot ni", "help"),
    # faq
    ("what is the difference between saving and investing", "faq"),
    ("apa maksud dana kecemasan", "faq"),
    ("why is budgeting important for students", "faq"),
    ("how do i stop impulse spending", "faq"),
    # out_of_scope
    ("who is the best footballer in the world", "out_of_scope"),
    ("tell me about the history of malaysia", "out_of_scope"),
    ("sing me a song", "out_of_scope"),
    ("macam mana nak masak rendang", "out_of_scope"),
    # history
    ("what were my last few purchases", "history"),
    ("tunjuk aku apa yang aku dah beli minggu ni", "history"),
    ("show the transactions i made yesterday", "history"),
    ("senarai transaksi makan aku", "history"),
    # afford_check
    ("do i have enough to spend rm45 on a hoodie", "afford_check"),
    ("aku boleh ke beli kasut rm120 hari ni", "afford_check"),
    ("is rm25 for dinner okay for my budget", "afford_check"),
    ("mampu ke aku keluar makan rm35", "afford_check"),
    # safe_daily
    ("what is the maximum i can use each day till allowance day", "safe_daily"),
    ("sehari aku boleh guna berapa sampai elaun masuk", "safe_daily"),
    ("how many days left before my allowance comes", "safe_daily"),
    ("tell me my daily limit please", "safe_daily"),
    # reduce_spending
    ("i would like to cut down on my food costs", "reduce_spending"),
    ("nak kurangkan duit yang aku habiskan untuk makan", "reduce_spending"),
    ("i am spending too much on transport, help", "reduce_spending"),
    ("macam mana nak kurangkan belanja hiburan", "reduce_spending"),
]
