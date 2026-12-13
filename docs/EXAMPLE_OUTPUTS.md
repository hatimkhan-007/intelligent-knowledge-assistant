# Example questions and actual outputs

These are **actual outputs** of this project's pipeline on the documents in `knowledge_docs/`
(`support_and_contact.txt`, `account_and_security.txt`, `plans_and_billing.txt`,
`student_portal_guide.pdf`). Real code ran for: file parsing, chunking, the embedding service,
ChromaDB storage and search, distance filtering, prompt building, answer parsing and source
citation.

**Two components are offline stand-ins, because this environment has no network:**
the embedding model is a word-hashing function and the language model is an *extractive reader*
that can only quote sentences present in the context it is sent (it is not a lookup of canned
answers; remove a document and the answer disappears). Therefore:
- answers read like quoted document sentences, not fluent Gemini prose;
- meaning-level paraphrases (`semantic` cases) cannot work with word hashing and are skipped here;
- distances are not comparable to real Gemini embeddings.

Run `python -m scripts.rag_eval` with your API key to produce the live version of this file.

## Direct

**Q:** When is the support team available?

**A:** Our support team is available Monday to Friday from 9 AM to 5 PM Pakistan Standard Time.

- Sources: support_and_contact.txt
- Grounded in knowledge base: True | best distance: 0.434 | chunks given to the model: 1
- Check: PASS

**Q:** How long is the password reset link valid?

**A:** A reset link is emailed to you and expires after one hour. For forgotten passwords use the Forgot password link on the login page. A verification link is sent to your email address and stays valid for 24 hours.

- Sources: account_and_security.txt, student_portal_guide.pdf (page 4)
- Grounded in knowledge base: True | best distance: 0.646 | chunks given to the model: 4
- Check: PASS

**Q:** How much does the Pro plan cost?

**A:** The Pro plan costs 12 US dollars per month and includes unlimited projects and 50 GB of storage. The Team plan costs 30 US dollars per month for up to ten members and adds shared workspaces and priority support.

- Sources: plans_and_billing.txt
- Grounded in knowledge base: True | best distance: 0.541 | chunks given to the model: 1
- Check: PASS

**Q:** What is the maximum file size for assignment uploads?

**A:** The maximum file size is 25 MB. Upload one file in PDF or DOCX format.

- Sources: student_portal_guide.pdf (page 2)
- Grounded in knowledge base: True | best distance: 0.485 | chunks given to the model: 1
- Check: PASS

**Q:** Where is the IT helpdesk located?

**A:** The IT helpdesk is located in Room 204 and is open from 8 AM to 4 PM on weekdays.

- Sources: student_portal_guide.pdf (page 4)
- Grounded in knowledge base: True | best distance: 0.698 | chunks given to the model: 3
- Check: PASS

## Multi Chunk

**Q:** When is the support team available and how long does the password reset link last?

**A:** Our support team is available Monday to Friday from 9 AM to 5 PM Pakistan Standard Time. A reset link is emailed to you and expires after one hour. Do not send passwords by email; support staff will never ask for your password.

- Sources: support_and_contact.txt, account_and_security.txt
- Grounded in knowledge base: True | best distance: 0.653 | chunks given to the model: 5
- Check: PASS

**Q:** What is the penalty for late assignment submissions and how many days do I have to appeal a grade?

**A:** Late submissions are accepted for up to 48 hours with a penalty of 10 percent per day. If you disagree with a grade, you can file an appeal within 7 days of publication. Chapter 3: Grades and Appeals

- Sources: student_portal_guide.pdf (page 2), student_portal_guide.pdf (page 3)
- Grounded in knowledge base: True | best distance: 0.544 | chunks given to the model: 2
- Check: PASS

**Q:** How much storage does the Pro plan include and how many days do I have to request a refund?

**A:** You can request a full refund within 14 days of your first payment on any paid plan. The Pro plan costs 12 US dollars per month and includes unlimited projects and 50 GB of storage. The Free plan includes one project and 100 MB of storage.

- Sources: plans_and_billing.txt
- Grounded in knowledge base: True | best distance: 0.562 | chunks given to the model: 2
- Check: PASS

## Unrelated

**Q:** What is the capital of France?

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 1.000 | chunks given to the model: 0
- Check: PASS

**Q:** Who won the football world cup in 2022?

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 0.795 | chunks given to the model: 1
- Check: PASS

**Q:** Write me a poem about the sea.

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 0.736 | chunks given to the model: 1
- Check: PASS

**Q:** How do I install Python on Windows?

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 0.934 | chunks given to the model: 0
- Check: PASS

## Near Miss

**Q:** Does the platform offer phone support?

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 0.804 | chunks given to the model: 4
- Check: PASS

**Q:** How many students are enrolled at the university?

**A:** The knowledge base has no information on that.

- Sources: none
- Grounded in knowledge base: False | best distance: 0.742 | chunks given to the model: 5
- Check: PASS

---
**14/14 checks passed.** Best distance of answerable questions: up to 0.698; of unanswerable ones: from 0.736. A MAX_DISTANCE around 0.72 separates them.

## Ingestion output

First run: indexed {'account_and_security.txt': 5, 'plans_and_billing.txt': 6, 'student_portal_guide.pdf': 5, 'support_and_contact.txt': 4}, failed {}.

Second run (duplicate ingestion): unchanged ['account_and_security.txt', 'plans_and_billing.txt', 'student_portal_guide.pdf', 'support_and_contact.txt'], indexed {} - no file was embedded again.

## Skipped here (need real embeddings, run live)

- At what times can I get hold of the help team?
- I forgot my login credentials, how do I get back into my account?
- How soon will I get my money back if I cancel my purchase?
- What is the deadline for contesting a mark I received?
