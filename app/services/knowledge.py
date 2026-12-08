"""FAQ retrieval (TF-IDF cosine) + financial-aid pointers.

The FAQ answers are general budgeting education. Swap/extend with rows from the
Banking FAQ Kaggle dataset: add them to data/faq_extra.json as [{"q":..., "a":...}].
"""
import json
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

FAQ = [
    {"q": "what is a budget apa itu bajet", "a_en": "A budget is a plan for how you will spend your money. List your income, then give every ringgit a job: needs, wants and savings.",
     "a_bm": "Bajet ialah pelan bagaimana anda akan guna duit. Senaraikan pendapatan, kemudian agihkan kepada keperluan, kehendak dan simpanan."},
    {"q": "50/30/20 rule how does it work", "a_en": "The 50/30/20 rule splits income into 50% needs, 30% wants and 20% savings. Students with a tight income can start with 60/25/15 and adjust.",
     "a_bm": "Peraturan 50/30/20 membahagikan pendapatan kepada 50% keperluan, 30% kehendak dan 20% simpanan. Pelajar boleh mula dengan 60/25/15 dan laraskan."},
    {"q": "emergency fund dana kecemasan apa itu", "a_en": "An emergency fund is money set aside for surprises like medical bills or a broken laptop. A common first target is one month of basic expenses, then build toward three.",
     "a_bm": "Dana kecemasan ialah wang yang diasingkan untuk perkara tak dijangka seperti kos perubatan atau laptop rosak. Sasaran mudah: belanja asas sebulan dahulu, kemudian tiga bulan."},
    {"q": "needs versus wants keperluan kehendak difference", "a_en": "Needs are things you cannot do without (food, transport to class, rent, bills). Wants are nice to have (bubble tea, streaming, new clothes). Ask: what happens if I skip this for a month?",
     "a_bm": "Keperluan ialah perkara yang mesti ada (makanan, tambang ke kelas, sewa, bil). Kehendak ialah yang 'best untuk ada'. Tanya diri: apa jadi kalau aku tak beli sebulan?"},
    {"q": "why track expenses kenapa perlu catat belanja", "a_en": "Tracking shows where small purchases quietly add up. Most people are surprised by how much goes on snacks, delivery and subscriptions.",
     "a_bm": "Mencatat belanja menunjukkan di mana perbelanjaan kecil terkumpul. Ramai terkejut betapa banyak habis untuk snek, penghantaran makanan dan langganan."},
    {"q": "compound interest faedah kompaun", "a_en": "Compound interest means you earn returns on your earlier returns, so money grows faster the longer you leave it. Starting early matters more than starting big.",
     "a_bm": "Faedah kompaun bermaksud anda dapat pulangan atas pulangan terdahulu, jadi wang membesar lebih laju jika dibiar lama. Mula awal lebih penting daripada mula besar."},
    {"q": "how to start saving macam mana nak mula menabung", "a_en": "Start small and automatic: move a fixed amount (even RM20) to savings the day your allowance arrives, before you spend. Increase it when income rises.",
     "a_bm": "Mulakan kecil dan automatik: asingkan jumlah tetap (walau RM20) ke simpanan sebaik sahaja elaun masuk, sebelum berbelanja. Tambah bila pendapatan naik."},
    {"q": "inflation what is it inflasi", "a_en": "Inflation is the general rise in prices over time, so the same ringgit buys less. It is one reason to track costs and keep savings growing.",
     "a_bm": "Inflasi ialah kenaikan harga secara umum dari masa ke masa, jadi satu ringgit boleh beli lebih sedikit. Sebab itu penting jejak kos dan kembangkan simpanan."},
    {"q": "impulse buying avoid elak boros", "a_en": "Try a 24-hour rule: wait a day before buying anything non-essential over RM30. Unfollow shopping pages and remove saved cards from apps.",
     "a_bm": "Cuba peraturan 24 jam: tunggu sehari sebelum beli barang tak perlu melebihi RM30. Unfollow akaun jualan dan buang kad tersimpan dalam aplikasi."},
    {"q": "peer pressure spending kawan tekanan rakan sebaya", "a_en": "It is fine to say 'I am on a budget this month'. Suggest cheaper plans (home-cooked meal, free campus events) so friendships do not depend on spending.",
     "a_bm": "Tak salah cakap 'bulan ni aku ketat bajet'. Cadang aktiviti murah (masak sama-sama, program percuma kampus) supaya persahabatan tak bergantung pada belanja."},
    {"q": "credit card kad kredit what is", "a_en": "A credit card lets you borrow money for purchases and pay later. If you do not pay the full balance on time you are charged interest and fees, so students should be very careful.",
     "a_bm": "Kad kredit membolehkan anda berhutang untuk beli dan bayar kemudian. Jika tak bayar penuh tepat masa, anda dikenakan faedah dan caj, jadi pelajar perlu berhati-hati."},
    {"q": "buy now pay later bnpl", "a_en": "Buy-now-pay-later splits a purchase into instalments. It makes spending feel smaller than it is and late fees add up, so count each instalment as part of your monthly budget.",
     "a_bm": "Beli-sekarang-bayar-kemudian memecahkan bayaran kepada ansuran. Ia buat belanja nampak kecil dan caj lewat bertambah, jadi kira setiap ansuran dalam bajet bulanan."},
    {"q": "how much should i save every month berapa patut simpan", "a_en": "A common target is 10 to 20% of income. If that is too hard, start at 5% and increase gradually; consistency beats the amount.",
     "a_bm": "Sasaran biasa ialah 10 hingga 20% pendapatan. Kalau susah, mula 5% dan tambah perlahan-lahan; konsisten lebih penting dari jumlah."},
    {"q": "saving vs investing difference simpanan pelaburan", "a_en": "Saving keeps money safe and accessible for short-term needs. Investing aims for higher growth over years but can lose value. Build an emergency fund first.",
     "a_bm": "Simpanan menjaga wang selamat dan mudah diakses untuk keperluan jangka pendek. Pelaburan menyasarkan pertumbuhan lebih tinggi jangka panjang tetapi boleh rugi. Bina dana kecemasan dahulu."},
    {"q": "why is budgeting important mengapa bajet penting students", "a_en": "A budget stops you running out of money before the month ends, reduces stress, and lets you plan for goals like a laptop or a trip.",
     "a_bm": "Bajet mengelak kehabisan duit sebelum hujung bulan, kurangkan tekanan, dan bantu rancang matlamat seperti laptop atau percutian."},
]

AID_OPTIONS = [
    {"name": "Hal Ehwal Pelajar (HEP) / Student Affairs office", "note_en": "Many universities run student welfare or emergency aid funds through HEP. Ask about eligibility and documents.", "note_bm": "Ramai universiti ada dana kebajikan atau bantuan kecemasan pelajar melalui HEP. Tanya syarat dan dokumen."},
    {"name": "Zakat office (state)", "note_en": "State zakat centres sometimes support students who qualify under the asnaf categories. Apply through your state zakat portal.", "note_bm": "Pusat zakat negeri kadangkala membantu pelajar yang layak di bawah golongan asnaf. Mohon melalui portal zakat negeri."},
    {"name": "University counselling / financial advisor", "note_en": "A counsellor can help you plan a repayment or spending recovery plan and point to other funds.", "note_bm": "Kaunselor boleh bantu rancang pelan pemulihan kewangan dan tunjuk dana lain."},
    {"name": "Campus food bank / free meal programmes", "note_en": "Check your student council or residential college for food support or free meal events.", "note_bm": "Semak majlis perwakilan pelajar atau kolej kediaman untuk bantuan makanan atau program makan percuma."},
]


_STOP = ["what", "is", "are", "a", "an", "the", "how", "does", "do", "of", "to", "in", "it", "i", "my", "me", "can", "should", "apa", "itu", "ke", "yang"]


class FaqIndex:
    """Two-tier retrieval. Tier 1 = curated student-budget FAQ (always wins when it matches).
    Tier 2 = Kaggle Banking FAQ rows (general finance terms), used only as a fallback.
    A naive single merged index dropped top-1 on the 30-query gold set from 0.90 to 0.60
    because banking questions out-ranked the curated ones, hence the tiers."""

    def __init__(self, extra_path=None):
        self.items = list(FAQ)
        self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words=_STOP)
        self.mat = self.vec.fit_transform([i["q"] for i in self.items])
        self.extra = []
        if extra_path and Path(extra_path).exists():
            self.extra = json.loads(Path(extra_path).read_text(encoding="utf-8"))
        if self.extra:
            self.vec2 = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words=_STOP)
            self.mat2 = self.vec2.fit_transform([r["q"] for r in self.extra])

    def answer(self, text, lang="en", min_score=0.12, extra_min=0.6, strict=False):
        t = text.lower()
        sims = cosine_similarity(self.vec.transform([t]), self.mat)[0]
        i = int(sims.argmax())
        if sims[i] >= max(min_score, 0.30):
            return self.items[i]["a_bm" if lang == "bm" else "a_en"], float(sims[i])
        if self.extra:
            s2 = cosine_similarity(self.vec2.transform([t]), self.mat2)[0]
            j = int(s2.argmax())
            if s2[j] >= extra_min:
                return self.extra[j]["a"], float(s2[j])
        if strict or sims[i] < min_score:
            return None, float(sims[i])
        return self.items[i]["a_bm" if lang == "bm" else "a_en"], float(sims[i])


_faq = None


def faq_index():
    global _faq
    if _faq is None:
        from app.config import BASE_DIR
        _faq = FaqIndex(BASE_DIR / "data" / "faq_extra.json")
    return _faq
