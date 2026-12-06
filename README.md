# Utility Bill Decoder (10P App Challenge 001)

An AI-powered app that reads K-Electric, LESCO and IESCO electricity bills, extracts their details and answers questions about them.

- **Live app:** https://utility-bill-ai.streamlit.app/
- **Demo video (2 min):** [`demo/demo.mp4`](demo/demo.mp4)
- **Setup, commands, AI usage, design decisions and limitations:** [`source/README.md`](source/README.md)
- **Generated results:** [`output/level1.csv`](output/level1.csv), [`output/level2.csv`](output/level2.csv)
- **LLM trajectory, prompts and coding-agent history:** [`trajectory/`](trajectory/)

Quick start:
```bash
cd source && python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env
python -m billdecoder.batch --bills ../test/bills --templates ../test/csv --out ../output   # 0 API calls (cached)
streamlit run app.py
```
