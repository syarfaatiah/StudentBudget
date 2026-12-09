# Knowledge documents for RAG

Every `.md` file in this folder (except this README) is added to the RAG knowledge base
(`app/services/rag.py`) when the app starts. Use it for real, sourced information students ask
about, for example a university's student-aid page, a zakat centre's education aid rules, or
PTPTN repayment information.

Start each file with front matter so the chatbot can show where the answer came from:

```markdown
---
title: Student emergency aid
source: Student Affairs office, UiTM
url: https://example.edu.my/aid
---
# Who can apply
Write the facts here in plain sentences, copied or summarised from the official page.

# How to apply
...
```

Each heading starts a new passage, and long sections are split into chunks of about 700 characters.

Rules:

* Only put in facts from an official source, and fill in `url` so users can check it.
* Re-check the page every semester; rates and eligibility rules change.
* Never put personal data here. Student transactions stay in the database and are never sent to the LLM.
* Restart the app after adding or editing a file.
