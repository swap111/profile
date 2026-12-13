# SwapnaLoka — the pen site of Swapnil Sapre

> **Builder · Innovator · Entrepreneur**
> Semiconductor, embedded-systems and deep-tech AI veteran · Advisor · Consultant · Coach · Program leader · Poet · Musician

SwapnaLoka (स्वप्नलोक, "the world of dreams") is Swapnil Sapre's personal profile site. It's a single fast, static page with no build step, plus a downloadable profile in PDF and Word.

---

## Who

Swapnil Sapre has spent **24+ years** in semiconductors and embedded systems, taking products **from spec to silicon to volume production**:

| | |
|---|---|
| **Now** | Head – Chip and Systems Engineering, **Ambient Scientific**: AI-processor chip, system and system software, spec to volume (2020–) · Strategic advisor to [Yadot](https://yadot.ai/) and [Mobil-Flex](https://mobil-flex.com/) · Skilling & mentoring partner of **Ketuna** (semiconductor, embedded, product and system skilling) (2026–) |
| **Before** | Western Digital (system architect, product line manager: SD / microSD / SSD / NVMe) · AMD · Freescale/NXP · Mindtree · Wipro |
| **Builds** | [Chiluka](https://chiluka.online) · [SwaraKul](https://swarakul.online) · **Damruki**: School of Rhythm & Seven Swaras (founder) · [**Suphala Care**](https://suphalacare.com): holistic nutrition & wellness with Dr Suguna Sapre, plus the [SuViva](https://suphalacare.com/suviva/) network |
| **Writes** | *Nuts and Bolts of Open Hardware* · *Python — a Kid's and Hardware Engineer's Perspective* · *Understanding Indian Music through Rhythms* · Hindi poetry *Noorana* (bhaav sangrah, as "Sopaan Noor"); with wife Subhavana as *Noorana*: new edition of *Noorana*, *Chuski*, *Agnipath ke Baais*, *Jo Mar Na Saka* (Ashwatthama) · and, on the Writing page, fiction by his daughter Swaana Sapre (age 10): *The Flying Monkey*, *The Alien's Castle* |
| **Plays** | Tabla (10 years in Madhya Pradesh incl. Khairagarh course, Shri Suresh Samant, Dr. Aneesh Pradhan) and Mridangam (10 years in Bengaluru, late Dr. Nandyala Ramamurthy) · album *Raam Gunjan* |
| **Sings** | Ghazal & nazm, bhajan, abhang, kirtan, Hindustani and Carnatic repertoire, folk and film |
| **Honours** | Recognized by the President of India (paper on re-engineering engineering education) · "Literary Colonel" (Hindi literature) · Freescale "BRAVO" award |
| **Interests** | Dharma & the poet-saints · Jyotish (Indian astrology) · Kho Kho & Kabaddi · solo travel · Nada Yoga · open hardware |
| **Studied** | M.S. VLSI CAD (Manipal) · IIM Bangalore PGSEM, Software Enterprise Management (2.5-year programme) · IIT Bombay DLP Embedded Systems · B.E. E&TC (BIT Durg) |

**Find him on:** [LinkedIn](https://www.linkedin.com/in/swapnils29/) · [YouTube: Bansuri Beats](https://youtube.com/playlist?list=PLEvT8t4QvqOaNjM0dtJCjaw-OOXxShNex) · [Facebook](https://www.facebook.com/swapsap1) · [Books on Amazon](https://www.amazon.in/s?i=stripbooks&rh=p_27%3ASwapnil%2BSapre&ref=dp_byline_sr_book_1)

---

## Profile documents

| File | What |
|---|---|
| [docs/SwapnaLoka_Profile_Swapnil_Sapre.pdf](docs/SwapnaLoka_Profile_Swapnil_Sapre.pdf) | 3-page designed profile (A4) |
| [docs/SwapnaLoka_Profile_Swapnil_Sapre.docx](docs/SwapnaLoka_Profile_Swapnil_Sapre.docx) | Same content as an editable Word document |
| [docs/Swapnil_Sapre_Conference_OnePager.pdf](docs/Swapnil_Sapre_Conference_OnePager.pdf) | Speaker / conference one-pager |
| [docs/Swapnil_Profile_Music_and_Arts.pdf](docs/Swapnil_Profile_Music_and_Arts.pdf) | Music & arts biography |

Both profile files are generated from one content source, [tools/build_profile.py](tools/build_profile.py). To change the wording, edit the lists at the top of that script and rebuild:

```bash
pip install python-docx reportlab
python tools/build_profile.py
```

---

## Site structure

```
index.html              Home: hero, about, explore tiles, connect
silicon.html            Silicon: Ambient Scientific spotlight + career timeline, education, papers
advisory.html           Advisory: companies advised, advisory areas, services, core expertise
ventures.html           Ventures: Chiluka, SwaraKul, Damruki, Suphala Care
writing.html            Writing & Poetry: books, LinkedIn articles/posts, Hindi poetry (Noor)
music.html              Music & Arts: repertoire, YouTube grid, beyond work
blog.html               Blog: The Swapnaloka newsletter essays (link to LinkedIn), series index, recent posts
blog/                   one page per article of "Sweat To Register To Reality" (#1-#41); blog/fig/ = diagram SVGs
blog_src/               cleaned Markdown of those articles (generated; no internal source notes)
assets/css/style.css    design tokens (navy · gold · saffron · cream), light + dark mode
assets/js/main.js       mobile menu, scroll reveal, footer year
assets/img/             portrait, logos, favicon; books/ = Amazon cover images
docs/                   downloadable PDFs / DOCX
tools/build_profile.py  generates the profile PDF + DOCX
tools/build_blog.py     builds blog.html + blog/*.html (copies menu/footer from index.html), feed.xml, sitemap.xml, robots.txt
tools/render_blog_figs.js  draws the Mermaid diagrams in blog_src/ as SVGs
```

Every page shares the same top menu (Home · Silicon & Systems · Advisory · Ventures · Writing & Poetry · Blog · Music & Arts · Connect), with the current page highlighted, and the same footer. The pages are plain HTML, so edit each file directly.

### Preview locally

```bash
python -m http.server 8080      # then open http://localhost:8080
```

Serve it over http as above. If you open `index.html` straight from disk, the YouTube embed refuses to play ("Error 153").

### Publish (GitHub Pages)

1. Push this repo to GitHub (`swap111/profile`).
2. **Settings → Pages → Deploy from branch → `main` / root**.
3. Live at **https://swapnaloka.online** (custom domain via the `CNAME` file; `swap111.github.io/profile/` redirects there).
4. DNS at Hostinger: four `A` records on `@` → `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`; four `AAAA` records on `@` → `2606:50c0:8000::153`, `2606:50c0:8001::153`, `2606:50c0:8002::153`, `2606:50c0:8003::153`; `CNAME` `www` → `swap111.github.io`. Then tick **Enforce HTTPS** in Settings → Pages.

It works the same on any static host (Hostinger, Netlify, Cloudflare Pages). Just upload the folder.

---

## Privacy notes

- The site and profile list only **public contact routes**: LinkedIn, YouTube, Facebook, Amazon, and the email already used on the conference one-pager. **No phone number.**
- The full executive resume (`Resume_*.docx/pdf`) contains a phone number and personal emails. It stays local and is **git-ignored**, so it's never published.

---

## Ideas for next steps

- Custom domain, for example `swapnaloka.in`, and an Open Graph share image.
- A direct Amazon link for *Noorana* (currently links to the author search).
- A few selected poems by "Noor" (Devanagari) and recordings of ghazals.
- A "Writing" feed that pulls the latest SwapnaLoka newsletter articles from LinkedIn.
- Testimonials, using the LinkedIn recommendations.
- A booking or contact form for advisory and speaking enquiries.

---

© Swapnil Sapre · SwapnaLoka

### Updating the blog

```bash
python tools/build_blog.py            # 1. clean articles #1-#41 from the drafts folder into blog_src/
node tools/render_blog_figs.js        # 2. draw their diagrams into blog/fig/*.svg (needs Chrome + the drafts' tools/node_modules)
python tools/build_blog.py            # 3. rebuild the pages with the figures
```

To publish more of the series, raise `MAX_NO` in `tools/build_blog.py`. To add an essay, drop a markdown file with front matter (title, theme, tag, summary, optional date and source) into `essays_src/` and give it card art in `ESSAY_ART`. If you change the menu or footer in `index.html`, re-run the build so the blog pages pick it up.
