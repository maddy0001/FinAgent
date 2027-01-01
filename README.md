# FinAgent

FinAgent reads a company's annual report (a PDF of 300 to 500 pages) and builds two things: a web page of charts, and an Excel file of working papers for a Chartered Accountant. It runs on an ordinary Windows laptop with 8 GB of RAM and no graphics card. It is free and open source.

![Report page for Infosys FY2026](docs/page.png)

**Contents:** [Why](#why) · [Start](#start) · [Three versions](#three-versions) · [What you get](#what-you-get) · [Predictions](#predictions-and-how-good-they-are) · [How it works](#how-it-works) · [Code](#code) · [Tests](#tests) · [Limits](#limits) · [Privacy](#privacy-and-safety) · [Licence](#licence)

## Why

A CA who takes on a new company spends hours copying figures out of a long PDF, checking that they add up, working out ratios, and searching the notes for bad news. FinAgent does that first pass in seconds and links every warning to its page, so the time goes into judgement.

- **Every figure has a source.** Each one shows the PDF page it came from, and the statements must add up.
- **Rules and arithmetic do the numbers.** AI is optional. It writes summaries and never supplies or changes a reported figure.
- **It is made for Indian practice.** Schedule III ratios, CMA data for bank loans, CARO and SA references, and legal size limits.
- **Nothing is a black box.** Each chart says how it was worked out, with the formula and the numbers.
- **It says how sure it is.** Predictions were tested on years the models had not seen, and the weak one was dropped.

## Start

1. Download this repository as a ZIP and extract it, for example to `C:\FinAgent`.
2. Double-click `1_FAST.bat`. The first time, it sets itself up in about 2 minutes, then opens in your browser.
3. Drop an annual report on the page and press **Build the report**. Add last year's report too, and it also compares the wording of the two years.

[GUIDE.pdf](GUIDE.pdf) has the full instructions, with screenshots and fixes for common problems. If something breaks, double-click `FIX_PROBLEMS.bat`.

## Three versions

| | 1. Fast | 2. Local AI | 3. Cloud AI |
|---|---|---|---|
| Start with | `1_FAST.bat` | `2_LOCAL_AI.bat` | `3_CLOUD_AI.bat` |
| Adds | All figures, charts, predictions, checks and working papers | A written summary, a forecast suggestion, answers to questions | Better writing, and a comment on each warning sign |
| Your report | Stays on the PC | Stays on the PC | Short extracts go to the AI provider |
| Needs | Nothing extra | About 1 GB download, once | Internet and a free key (Groq, Gemini or OpenRouter) |

## What you get

### A web page

One file that opens in any browser, also without internet.

| Section | What it shows |
|---|---|
| Summary | Main figures, a health score, and what to read first |
| Performance | Growth, margins, why profit changed, where each ₹100 of sales goes |
| Balance sheet and cash | What the company owns and owes, profit against cash, days money is tied up |
| Returns, debt and tax | Return on equity and capital, why it changed (DuPont), loans against cash, tax rate |
| Forecast and what-if | Five years in three cases, with sliders |
| Predictions | Range of sales and profit, and the chance of a bad year |
| What matters most | Which 1% change moves profit most, break-even, and the growth the share price assumes |
| Against other companies | Each ratio against the Nifty 500 or a sector |
| Ideas for the company | Steps with their worth in rupees |
| CA desk | Legal limits, Schedule III ratios, analytical review, client questions, bank finance |
| Warning signs | Audit, legal and governance wording with page links, where in the report it sits, and what is new since last year |
| Find in the report | Search by question, with pages |
| Figures and sources | Every figure with its PDF page, and the arithmetic checks |
| 3D view | Sales, profit and cash by year in 3D, and profit for 49 combinations of growth and margin |
| How everything is calculated | Every formula and method in one place, with the company's own numbers |

Every chart also has its own "How is this calculated?" line:

![How a chart is explained](docs/how.png)

<details><summary><b>More pictures</b></summary>

![What matters most](docs/drivers.png)
![Against other companies](docs/peers.png)
![New in this year's wording](docs/wording.png)
![Returns, debt and tax](docs/returns.png)
![3D view](docs/3d.png)

</details>

### An Excel file with live formulas

| Tab | Use |
|---|---|
| Dashboard, Company_Ideas | Overview with charts, and ideas with their worth |
| Predictions | Ranges, chances, comparison with other companies, new wording |
| CA_Checklist | Legal limits that apply, and questions for the client |
| Insights, Red_Flags | Findings and warning signs, with page, standard or CARO clause and next step |
| SchIII_Ratios | Schedule III ratios, the 25% change test and draft explanations |
| CMA_Data | Draft CMA Forms II to VI, with MPBF |
| Audit_Planning | Materiality (SA 320) and analytical review (SA 520) |
| Ratios, Forensic | Credit ratios, Altman Z'', Piotroski F and Beneish M |
| Assumptions, Model, Valuation | Forecast in three cases, and a DCF |
| How_Calculated | How every figure and chart is worked out, with this company's numbers |
| Actuals, Checks, Extracted, Audit_Log | Each figure with its source page, arithmetic checks and what the tool did |

### A library of past reports

Every run is kept with its date, version, checks and result. Search it, set a status, add a note, delete and put back.

![Library](docs/library.png)

```
input/Infosys/INFY_FY2026.pdf
output/All reports.csv                                one line for every run
output/Infosys/2027-01-01 10.31 FY2026 Fast/          one folder for every run
    INFY_FY2026_Fast.xlsx   INFY_FY2026_Fast.html   Run details.txt
```

## Predictions, and how good they are

![Predictions](docs/predictions.png)

The question was whether the figures in one annual report say anything useful about the next year. Some do and some do not, so each idea was tested first, and only what worked was kept.

**Data.** 22,259 company-years of 3,826 US listed companies, fiscal 2010 to 2024, from the official SEC [XBRL frames API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). No free source of the same size was found for India. So 382 Nifty 500 companies (755 company-years, without finance companies) were used as a second test.

**Inputs.** Nine ratios from the report: sales growth, operating margin and its change, sales to assets, liabilities to assets, cash from operations to assets, accruals, current ratio and asset growth.

**Split by time.** Learn on years up to 2018, widen the ranges on 2019 and 2020, then test on 2021 to 2024 (6,922 company-years). The Indian companies were not used to train the models, apart from one growth adjustment described below. After the test, the shipped version learns from all the US years.

### Chance of a bad year: logistic regression

AUC is 0.50 for a guess and 1.00 for a perfect ranking. Each model is used only for companies that are fine today, for example "a loss next year" only when there is a profit this year.

| Next year | AUC, US | AUC, India | Riskiest quarter: it happened (US) | Safest quarter: it happened (US) | Shown? |
|---|---|---|---|---|---|
| Sales fall | 0.66 | 0.68 | 50% | 20% | Yes |
| A loss | 0.74 | 0.80 (only 11 cases) | 29% | 4% | Yes |
| Operations use up cash | 0.78 | 0.75 | 19% | 1% | Yes |
| Operating profit falls | 0.56 | 0.58 | 57% | 42% | **No, hardly better than a guess** |

### Range of sales and profit: 300 most similar companies

The tool finds the 300 past company-years with the closest ratios (k-nearest neighbours) and shows what happened to them next. For years two and three it draws 1,000 random paths.

| Test | This method | Assume last year's growth again |
|---|---|---|
| Average error in next year's growth, US | 12.8 points | 17.7 points |
| Average error in next year's growth, India FY2026 | 11.1 points | 14.4 points |
| Real sales inside the "8 of 10" range | 79% US, 81% India | |
| Real operating profit inside that range | 75% US, 80% India | |
| Real sales after three years inside that range, US | 80% | |

### What to keep in mind

- In the Indian group, bad years were rarer than the models said: sales fell in 14% of cases against 23% predicted. Today's Nifty 500 holds companies that did well, which explains part of it. So the page shows the level against the average company first, and calls the chances US based.
- Indian companies grew faster. The ranges are moved up by about 4 points, learnt on years up to FY2025 and tested on growth into FY2026.
- Small and unlisted Indian companies were not tested.
- Three-year ranges were tested on starts from 2019 to 2022, so that test overlaps the two years used to widen the ranges.
- The models see ratios only. They do not know about new orders, a lost customer or a change in law.

### Tried and left out

| Idea | Why |
|---|---|
| Predicting whether profit will fall | AUC 0.56 to 0.58 |
| Benford's law on the digits of the report | Well-run companies such as Infosys and TCS "failed" it, so it would raise false alarms |

### Other methods

- **Wording comparison.** Each sentence on an important topic is matched with last year's report by the words they share (Jaccard similarity). Sentences with no close match are listed. Numbers are ignored.
- **Comparison with other companies.** Percentiles of ratios for 400 large listed Indian companies, by sector.
- **Growth the share price assumes.** The DCF is solved backwards (bisection) for the sales growth that gives today's price.
- **Return on equity.** The change is split exactly into margin, use of assets and borrowing with a logarithmic mean.
- **Find in the report.** BM25 ranking over the pages.

### Small enough for any laptop

Training uses pandas and scikit-learn, but the PC needs neither. The result is three small files in `app/data` (under 300 KB), read with plain Python in less than a tenth of a second.

To build them again:

```
pip install pandas scikit-learn requests
python research/1_get_sec_data.py
python research/2_get_india_data.py
python research/3_build_model.py        # writes app/data and research/results.json
```

Raw downloads stay in `research/data`, which is not in Git. All test results are in [research/results.json](research/results.json).

## How it works

```mermaid
flowchart LR
    A[PDF] --> B[Read every page]
    B --> C[Find profit and loss,<br/>balance sheet, cash flow]
    C --> D[Sort each line<br/>into a category]
    D --> E{Does it add up?}
    E -->|no| C
    E -->|yes| F[Ratios, scores,<br/>forecast, predictions]
    B --> G[Warning signs,<br/>new wording]
    F --> H[Excel file]
    F --> I[Web page]
    G --> H
    G --> I
    J[AI, optional] -.writes text.-> I
```

1. **Find.** Pages are scored by their wording and layout. Several candidates are tried, and the ones whose arithmetic holds win.
2. **Choose one basis.** Consolidated or standalone throughout, never a mix.
3. **Sort.** Rules put each line into a category. Your own labels go into `my_labels.csv`.
4. **Check.** For example, assets = liabilities + equity, and the cash flow ends at the cash balance.
5. **Work out and write.** The Excel file keeps live formulas, so a change in Assumptions updates the forecast and valuation.

It reads Ind AS and older AS (Schedule III Division I) formats, and US 10-K wording.

## Code

| File in `app` | Job |
|---|---|
| `extract.py`, `classify.py` | Find the statements and sort the lines |
| `insights.py`, `redflags.py`, `advice.py`, `ca_tools.py` | Scores, warning signs, ideas and CA working papers |
| `predict.py`, `changes.py`, `data/` | Predictions, comparison with other companies, wording comparison |
| `explain.py` | The explanation of every chart and figure |
| `model_writer.py`, `dashboard_sheet.py` | Excel file |
| `view.py`, `web/` | Web page and hand-written SVG and canvas charts, without outside libraries |
| `web.py`, `ask.py`, `library.py` | Local app, the search in the report, and the folders and run history |
| `local_ai.py`, `ai.py` | Local engine (Ollama) and cloud providers |
| `fetch.py` | Downloads annual reports from NSE |
| `doctor.py`, `selftest.py` | Repair and tests |
| `../research/` | Downloads the data, and trains and tests the models |

It needs three Python packages on the PC: PyMuPDF, openpyxl and requests.

On Linux or macOS:

```
python -m venv .venv && . .venv/bin/activate
pip install -r app/requirements.txt
python app/web.py                                     # the app
python app/finagent.py this_year.pdf last_year.pdf    # or straight from the command line
```

Local AI sets itself up on Windows. On other systems, install [Ollama](https://ollama.com) first.

## Tests

`python app/selftest.py --fast --india` builds three sample reports with known answers (US 10-K, Ind AS, small company) and checks what the tool reads. It also tests the predictions, the wording comparison, the download, the local app and the library, and it fails when a chart has no explanation. GitHub runs it after each push, and runs the Windows setup too.

It was also run on ten real annual reports: Infosys and TCS (two years each), Shera Energy, Concord Enviro Systems, Balaji Phosphates, Kritika Wires, S Chand and Orbis Financial. The arithmetic checks passed on all of them. That is a small sample, so compare the main figures with the PDF before you rely on a new report.

## Limits

- It gives drafts for professional review, not an audit opinion, a CMA certificate, a credit rating or investment advice.
- Banks, NBFCs and insurers use different formats. The tool warns you, and gives them no score and no prediction.
- Warning signs come from wording. A missing one does not prove there is no problem.
- Scanned PDFs need Tesseract (`app\add_ocr.bat`), and OCR can misread digits.
- Legal limits were checked on 1 January 2027. Confirm the current law.
- Annual reports come out once a year, so this is the latest filed report, not live data.

## Privacy and safety

- Fast and Local AI keep the report on the PC. Cloud AI sends extracts to the provider you choose, so do not use it for confidential client files.
- The app answers only to the PC it runs on.
- `config.ini` (which can hold a key), `input`, `output`, `logs`, `runtime` and `models` are excluded from Git.
- Downloaded programs are checked against known SHA-256 fingerprints.

## Licence

AGPL-3.0. The PDF library, PyMuPDF, is licensed under the AGPL or a paid commercial licence from Artifex, so a closed-source version needs that licence or a different PDF library.

SEC data is public. Sector percentiles were worked out from figures on Yahoo Finance, and the figures themselves are not included. Check the terms of NSE and Yahoo Finance before commercial use.
