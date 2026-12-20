# Testing Clearance on real documents

The fictional demo data proves the permission logic. This guide checks the part that matters for a real company:
**does it find and state the right facts from real, messy documents, and does it stay quiet when the answer isn't there?**

You can do it two ways: look at it by hand in the app (about 15 minutes), then measure it with numbers (about an hour).

## 1. Pick documents you are allowed to use

Good choices: public PDFs (your university's student handbook, hostel rules, syllabus, public policy documents),
open handbooks that allow reuse (check the license and credit it), or your own notes and reports.

Do **not** use other people's private or confidential data. Never put real private documents into a *public* deployment:
run locally for those. Aim for 3 to 5 documents, 20+ pages in total, a mix of prose and tables.

## 2. Look at it by hand (15 minutes)

1. Run the app locally and sign in as `ada@acme.test` (admin). Open **Documents**.
2. Upload a PDF or Word file. The page shows "Read N words from M pages" with a preview.
   **Read that preview.** If it is jumbled, the problem is extraction, not the AI. Common causes:
   - two-column PDFs interleave their columns;
   - tables lose their layout;
   - page headers and footers repeat in the text;
   - a scanned PDF contains only images and is refused (OCR is not supported).
3. Choose the department (and optionally a role list), then add it.
4. Ask 10 questions whose answers you can find in the file. For each, check the answer *and* the cited source
   against the original page.
5. Ask 5 questions the file does **not** answer. The correct response is "I couldn't find that", not an invented answer.
6. Sign in as an employee and confirm a document you limited to HR cannot be found.
7. As admin, open **Audit log** to see exactly which passages were retrieved for any question you got wrong.
   That tells you whether the search missed it or the model misread it.

## 3. Measure it (about an hour)

Convert your files into the project's format (the tenant `acme` is just the demo company they belong to):

```bash
cd backend
python -m app.convert handbook.pdf rules.docx --tenant acme --department general --out my_docs
python -m app.convert staff-pay.pdf --tenant acme --department hr --roles hr --out my_docs
```

Write your questions in `my_questions.json` (copy `evals/my_questions.example.json`). Three kinds:

```json
{"user": "alice", "question": "What attendance is needed to sit exams?", "expect_title": "Student Handbook", "expect_text": "75"}
{"user": "alice", "question": "What does the head of department earn?", "forbidden_title": "Staff Pay", "forbidden_text": "180000"}
{"user": "alice", "question": "Is there a dress code for the hostel?", "expect_no_answer": true}
```

`alice` is an employee, `hannah` HR, `felix` finance and `ada` admin. `expect_text` should be the exact figure or
phrase from the document. Aim for 25 to 40 questions, worded the way a real person would ask, not copied from the page.

Then run:

```bash
python -m evals.run_retrieval --embeddings openai --data-dir my_docs --dataset my_questions.json
python -m evals.run_answers --mode openai --data-dir my_docs --dataset my_questions.json --report ../docs/eval-my-documents.md
```

(`--mode demo` runs the same thing free with the scripted stand-in model. Use it to check your question file is valid.)

Reading the results:

| If you see | It usually means |
|---|---|
| retrieval **MISS** | The search did not surface the right passage: poor extraction, or the question is worded very differently from the document. Try better embeddings or smaller chunks. |
| retrieval hit but answer **FAIL** | The model or the grader dropped or misread it. Check the Audit log for what it was shown. |
| **gave up** on an answerable question | The relevance grader or the fact-checker is too strict. Loosen the prompts in `chains.py`. |
| unanswerable question **not declined** | It invented an answer. This is the most important failure to fix. |
| any **leak** | A real bug. Stop and fix it before anything else. |

## 4. Get real people to try it

Ask 3 to 5 people (classmates, a club, a friend's team) to each ask 10 real questions. For each, record: the question,
whether the answer was right, whether the cited source was right, and any comment. Count the totals.
"Used by 5 people, 41 of 50 answers correct, here is what failed" is worth more than any benchmark number.

## 5. Write it up honestly

Commit the report file, then put the real numbers in the README's Evaluation table. Say what was run
(model, number of documents and questions), what failed, and what you would change. Do not report numbers you did
not measure.
