# 🏆 AutoPoster Gold AI: Educational Infographic & Facebook Autonomous Publisher

### Pembaruan pengalaman pengguna

- Studio menyediakan **Simpan Draft**, status perubahan, dan peringatan sebelum meninggalkan edit. **Judul Catatan** tidak mengubah teks pada gambar; render ulang menggunakan prompt gambar tersimpan.
- Preferensi Fanspage (bahasa, rasio, jadwal, autopilot, dan jeda halaman) diterapkan bersama melalui **Simpan Preferensi**.
- Riwayat mendukung pencarian judul dan filter status pada seluruh data. Daftar topik dapat diringkas.
- Status Gemini hanya menyatakan terhubung setelah uji koneksi berhasil pada sesi tersebut. Muat ulang memerlukan verifikasi kembali.
- Analitik menampilkan “Belum cukup data” sebelum tersedia metrik, serta waktu pembaruan terakhir. Pemenang dihitung dari skor performa terkumpul.
- Jalankan pengujian alur UI tanpa layanan eksternal dengan `node --test tests/ui_state.test.cjs`; pengujian API menggunakan `python -m pytest -p no:cacheprovider` dengan database sementara.

Aplikasi cerdas untuk memproduksi konten edukasi visual (poster infografis geologi & pencarian emas ala *vintage field guide*) menggunakan **Google Gemini API (Gemini Flash & Gemini Flash Image)** atau **OpenAI**, mempublikasikannya ke Facebook Fanspage via **Facebook Graph API**, serta mengoptimalkan topik postingan secara mandiri menggunakan **Feedback Learning Loop** berdasarkan data jangkauan (*Reach & Engagement*).

---

## ✨ Fitur Utama

1. **Manajemen Multi-Fanspage**:
   * Kelola beberapa Fanspage sekaligus dari halaman **Fanspage** khusus: tambah, verifikasi, jeda, dan hapus.
   * Setiap halaman punya **token, jam posting, bahasa konten, rasio poster, dan sakelar autopilot sendiri**.
   * **Pembelajaran topik dipisah per halaman** — audiens tiap Fanspage berbeda, jadi bobot topiknya juga berbeda.
   * **Konten diproduksi per halaman** (tidak dikembarkan): tiap Fanspage punya jadwal dan antrean sendiri.
   * Pemilih halaman aktif di header; Studio dan Analitik otomatis mengikuti halaman yang dipilih.
2. **Dashboard Interaktif Berbasis Web (Dark Gold Geology Theme)**:
   * Input dan simpan seluruh kredensial (**Gemini API Key, OpenAI API Key, Facebook Page ID, Page Access Token**) langsung dari UI tanpa perlu mengedit file kode.
   * **Pilihan mesin AI**: penyedia naskah dan penyedia gambar dipilih terpisah (Gemini atau OpenAI) — misalnya naskah dari Gemini, poster dari `gpt-image-2.5-flare`. Model OpenAI dipilih dari dropdown berisi model yang masih berlaku (GPT-6.1 Sol, GPT-6 Luna, GPT-6 Astra, GPT-5.6 Terra; GPT Image 2.5 Flare/Sunburst, GPT Image 2) atau diketik manual; model yang sudah dihentikan OpenAI (mis. `gpt-5-mini`, `gpt-image-1`, `dall-e-3`) otomatis diganti saat aplikasi menyala. Berlaku untuk generate manual, render ulang, autopilot, dan evolusi topik. Hanya kunci penyedia yang dipilih yang wajib diisi.
   * **Kendali biaya** (tab Pengaturan): *Tingkat Penalaran Teks* (default Rendah — token "berpikir" ditagih sebagai output, dan caption tidak butuh penalaran berat), *Kualitas Gambar OpenAI* (default Sedang ±$0,04/gambar; *Otomatis* bisa memilih kualitas mahal), dan model gambar Gemini hemat `gemini-3.1-flash-lite-image` (±$0,034 vs ±$0,067/gambar). Rasio poster Fanspage kini juga dikirim ke model gambar Gemini.
   * **Identitas visual per Fanspage**: tiap Fanspage memilih *Tema Warna Poster* di tab Fanspage — 9 pilihan: Vintage Parchment, Midnight Gold, Forest & Copper, Desert Sunset, Glacier Blue, Blueprint, Volcanic, Crimson Ore, atau Sage & Clay — dan paletnya dipaksakan ke prompt gambar. Setiap poster diberi **watermark nama Fanspage** di pojok kanan bawah; watermark digambar oleh aplikasi (bukan diminta ke AI), jadi ejaan dan posisinya selalu tepat tanpa biaya tambahan.
   * **Rasio poster standar 4:5** (1080×1350). Rasio ini adalah rasio potret tertinggi yang diterima Instagram, dan tampil penuh di feed Facebook, sehingga satu poster bisa dipakai untuk keduanya. Pilihan lainnya hanya 1:1. Fanspage yang masih tersimpan dengan rasio lama (3:4) otomatis dipindah ke 4:5 saat aplikasi start.
   * Model gambar OpenAI `gpt-image-2` ke atas membuat poster tepat sesuai rasio Fanspage (4:5 = 1088×1360, atau 1:1). Model lama (dan model yang menolak ukuran itu) memakai kanvas terdekat, yaitu potret 2:3 atau persegi.
   * Uji coba validitas API Key dan token dalam 1 klik.
   * Responsif penuh: navigasi tab tetap terjangkau di HP, tablet, dan desktop.
   * Seluruh aset UI (Tailwind, Alpine, FontAwesome) di-*bundle* lokal di `static/vendor/` — dashboard tetap utuh tanpa koneksi internet.
3. **AI Content Studio & Live Facebook Feed Mockup**:
   * **Gaya konten mengikuti postingan yang viral** (laporan Meta Agu–Okt 2026 dari profil prospeksi emas dengan audiens yang sama):
     * **Caption**: satu paragraf pendek (±250–450 karakter) dengan pembuka tegas maksimal 12 kata, alasan fisika/geologi yang sederhana, dan satu tips lapangan, lalu baris berisi 3–5 hashtag. Tanpa poin-poin, cerita orang pertama, CTA "save this", atau disclaimer bertumpuk. Di laporan itu, caption panjang yang dipecah banyak paragraf justru paling sepi.
     * **Poster**: satu adegan cutaway 3D yang dramatis dengan emas terlihat jelas, judul 2–5 kata, maksimal 6 label pendek, opsional satu strip foto kecil. Tanpa paragraf teks, daftar tips bernomor, atau kotak disclaimer.
     * **Topik identifikasi batu & mineral** (kategori Geology/Minerals yang judulnya tentang batu, mis. pirit, kuarsa, gossan, black sand) memakai **katalog spesimen**: 4–6 foto spesimen realistis berdampingan, masing-masing dengan nama dan satu ciri pembeda, dan caption-nya ditutup ajakan mengirim foto batu temuan pembaca. Format ini yang memancing penambang memamerkan koleksinya di komentar. Topik sungai, alat, strategi, dan aturan tetap memakai adegan cutaway.
     * **Format bertanya ke pembaca (aktif 29 Des 2026 00:00 WIB)**: dasarnya riset pesaing 21 Des 2026. Di profil geologi emas bercentang biru dengan audiens mirip kita, poster pertanyaan sederhana mendapat 33 komentar/21 share dan jajak 4 pilihan 12/9, sedangkan papan info padat 6 bagian hanya 1–9 komentar.
       * **1 dari 4 postingan tiap Fanspage** bertanya ke pembaca: setelah tiga postingan biasa, postingan berikutnya memakai **poster pertanyaan** (topik adegan) atau **jajak 1–4** (topik spesimen).
         * Poster pertanyaan: judulnya pertanyaan 3–8 kata, satu adegan dengan tepat 3 label dan satu lingkaran zoom, ditutup banner pertanyaan kedua.
         * Jajak: 4 spesimen dalam grid 2×2 dengan lencana nomor dan alat skala. Pertanyaannya soal temuan atau pilihan pembaca, bukan kuis.
         * Caption menutup dengan pertanyaan poster atau meminta jawaban nomor 1–4.
       * **Semua caption topik adegan ditutup satu pertanyaan pilihan** yang bisa dijawab satu-dua kata. Sebelumnya opsional, dan hanya 15–31% caption 14 hari terakhir berakhir dengan pertanyaan.
       * **Katalog spesimen diberi palu geologi, penggaris, atau koin** sebagai skala. Ini menjawab komentar "AI trash" dan "SG tanpa timbangan".
       * **Mengapa baru 29 Des**: menunggu tes frekuensi posting (TVR & MF 6×/hari, dibandingkan 22–28 Des) selesai supaya hasilnya tidak tercampur. Pengaturnya `QUESTION_FORMAT_START` dan `QUESTION_EVERY` di `core/post_format.py`.
       * **Pencatatan dan penilaian**: format tiap postingan disimpan di `posts.poster_layout` (`scene`, `specimen`, `question`, `poll`). Riwayat memberi lencana *Poster pertanyaan* / *Jajak 1–4*, dan kartu Penghasilan menampilkan $/post dan rata-rata komentar per format. Nilai dari $/post, karena komentar bisa datang dari negara ber-CPM rendah. Membuat ulang caption mempertahankan format posternya.
   * *Progress pipeline* dengan penghitung waktu berjalan dan nama model yang benar-benar dipakai.
   * Preview menyerupai feed Facebook asli: caption terpotong 3 baris dengan "Lihat selengkapnya", poster tampil penuh sesuai rasio.
   * Editor caption & judul poster, penghitung karakter, dan tombol salin caption.
   * **Dialog konfirmasi sebelum publish** — menampilkan nama Fanspage tujuan dan cuplikan caption.
   * **Anti publish ganda**: postingan dikunci dengan status *Sedang Dipublikasikan* selama unggahan berlangsung, jadi klik ganda atau dua tab terbuka tidak pernah menghasilkan postingan kembar di Facebook. Bila aplikasi mati di tengah unggahan, postingan ditandai *Gagal* dengan peringatan untuk memeriksa Fanspage sebelum publish ulang.
   * **Coba ulang saat gangguan jaringan**: bila unggahan autopilot gagal *sebelum* sampai ke Facebook (DNS gagal, koneksi ditolak), postingan dikirim ulang otomatis tiap 5 menit selama 1 jam; email baru dikirim bila tetap gagal. Koneksi yang putus di tengah unggahan tidak diulang, supaya tidak tayang dua kali.
   * **Coba ulang saat layanan AI gangguan sesaat**: bila pembuatan caption atau poster gagal karena layanan AI lambat (timeout), koneksinya putus, atau sedang sibuk (HTTP 429 *rate limit* / 5xx), slot itu dijalankan ulang otomatis tiap 5 menit selama 1 jam; email baru dikirim bila tetap gagal. Galat yang tidak hilang dengan menunggu (API key ditolak, saldo/kuota habis, prompt ditolak) tetap langsung diemailkan. Coba ulang dibatalkan bila Fanspage itu sudah mendapat postingan lain sejak slotnya, atau autopilot-nya dimatikan.
   * **Cadangan otomatis ke penyedia AI lain** (Pengaturan > Mesin AI, default aktif). Bila penyedia yang dipilih menolak akun (kredit/kuota habis, kunci ditolak), caption, poster, balasan komentar, komentar promo, dan evolusi topik langsung dibuat dengan penyedia satunya (OpenAI ↔ Gemini), asal kuncinya terisi. Gangguan sesaat tetap dicoba ulang dengan penyedia utama dulu; penyedia lain baru dipakai di percobaan terakhir slot, bukan melewatkan slot. Setiap panggilan tetap mencoba penyedia utama lebih dulu, jadi begitu kredit diisi ulang aplikasi kembali sendiri. Selama penyedia utama menolak, dasbor menampilkan banner dan satu email "Kredit … habis — isi ulang" dikirim untuk seluruh jaringan (bukan per Fanspage). Postingan buatan cadangan ditandai `posts.ai_fallback` (lencana "Cadangan Gemini" di Riwayat) agar reach-nya bisa dibandingkan. Kredit habis dikenali dari kode OpenAI (`insufficient_quota`, `billing_hard_limit_reached`, `billing_not_active`, HTTP 402) maupun dari isi pesannya: 10–11 Des 2026 kredit habis datang tanpa kode itu, sehingga 16 slot dicoba ulang sejam masing-masing lalu dilewati padahal kunci Gemini terisi. **Uji Koneksi Gemini** kini juga memeriksa model gambarnya.
   * Buka ulang postingan lama dari Riwayat ke Studio, render ulang gambar, atau hapus draft (beserta file posternya).
4. **Feedback Learning Loop (Kecerdasan Adaptif)** — tiap Fanspage belajar dari **reach**-nya sendiri, dalam dua tahap:
   * **Tahap Uji**: setiap topik dasar diposting **tepat sekali** di Fanspage itu (urutan acak, tanpa pengulangan) sebelum ada topik yang diulang. Kartu Analitik menampilkan progresnya, mis. *12/40*.
   * **Tahap Fokus** (setelah semua teruji): 90% postingan **merotasi 3 pemenang reach teratas** — #1 → #2 → #3 → #1 … Untuk setiap pemenang, **variasi AI yang belum tayang dipakai lebih dulu** (±90% mirip); bila habis, topik pemenang itu sendiri diposting ulang dengan caption & poster baru, kecuali halaman itu baru menayangkannya kurang dari 72 jam lalu (lihat *Tanpa judul kembar*). 10% sisanya tetap eksplorasi topik yang paling jarang dipakai, untuk menangkap perubahan selera audiens.
   * **Pemenang dinilai per keluarga topik**: topik dasar beserta semua variasinya dinilai dari **gabungan reach seluruh postingannya** di halaman itu. Variasi yang gagal ikut menurunkan peringkat keluarganya, jadi satu postingan uji yang kebetulan viral tidak bisa mengunci posisi #1 selamanya.
   * **Peredam postingan viral**: skor keluarga dihitung seolah ada 3 postingan tambahan dengan reach setara median halaman. Topik yang baru punya satu postingan dianggap mendekati rata-rata sampai terbukti lewat postingan berikutnya. Dashboard menampilkan rata-rata reach asli beserta jumlah postingannya.
   * **Pemenang baru**: peringkat selalu memakai angka reach terbaru (diperbarui tiap malam). Bila #1 berganti, rotasi dimulai lagi dari #1 yang baru.
   * **Hanya postingan gaya baru yang dinilai**: peringkat pemenang hanya memakai postingan sejak 31 Okt 2026 07:00 WIB, saat caption pendek dan poster adegan mulai dipakai (`STYLE_EPOCH`). Reach postingan gaya lama sekitar sepertiga gaya baru dan tidak mencerminkan performa topik sekarang. Contohnya topik detektor: dulu ±1.200, sekarang ±39.000 di Strike Gold Archive.
   * **Uji silang antar-Fanspage**: subjek yang terbukti menang di Fanspage lain dicoba **2 kali** di Fanspage ini, di **1 dari setiap 4 slot**, sebelum kembali ke rotasi biasa.
     * **Syarat pemenang**: minimal 3 postingan gaya baru yang sudah matang di Fanspage asal, dengan reach teredam minimal 2× median Fanspage itu.
     * **Isi uji**: uji pertama memakai topik dasarnya, ditulis ulang dengan gaya sekarang. Uji kedua memakai varian terbaik dari Fanspage asal, supaya sudutnya berbeda.
     * **Keputusan akhir**: setelah uji, reach Fanspage ini sendiri yang menentukan apakah subjek itu masuk 3 pemenangnya. Subjek yang sudah ada di rotasi sendiri tidak diuji.
     * **Tampilan**: kartu Analitik menampilkan *Antrean Uji Silang*, dan Riwayat memberi badge *Uji silang* pada postingannya.
     * **Pencatatan**: setiap postingan menyimpan alasan topiknya dipilih (`pick_reason`: `test`, `focus`, `explore`, `trial`), supaya hasil tiap jenis pilihan bisa dibandingkan.
   * **Batas jaringan: satu subjek paling banyak 2 kali per 24 jam di semua Fanspage**. Audiens keempat Fanspage banyak yang sama. Saat topik detektor jadi pemenang di semua halaman (akhir Nov 2026), postingan detektor ke-1 dan ke-2 dalam sehari masih 7–17× median, tetapi yang ke-3 dan ke-4 jatuh ke ±0,5×.
     * **Cara menghitung**: sebelum memilih topik, sistem menghitung berapa kali keluarga topik itu (topik dasar beserta variasinya) tayang di semua Fanspage dalam 24 jam terakhir. Draft dan upload gagal tidak dihitung.
     * **Bila sudah 2 kali**: subjek itu ditahan. Rotasi memakai pemenang berikutnya dan melanjutkan urutan dari situ, jadi pemenang yang ditahan kembali di gilirannya. Bila ketiga pemenang ditahan, dipakai pemenang #4–#6. Uji silang menunggu sampai subjeknya bebas, dan eksplorasi melewatinya. Tahap Uji topik dasar baru juga mendahulukan topik yang belum penuh; topik yang penuh baru dipakai bila semua sisanya juga penuh. Karena semua Fanspage menguji topik yang sama sekaligus, hal itu tetap sering terjadi: 17–19 Des 2026 kelima topik baru tayang 3–4× dalam 24 jam, dan postingan ke-3/ke-4 tetap 1,1× median.
     * **Tampilan**: di kartu Analitik, pemenang yang ditahan diberi tanda *jeda s/d jam:menit*. Batasnya diatur `NETWORK_FAMILY_CAP` dan `NETWORK_WINDOW_HOURS` di `core/feedback_loop.py`.
   * **Tanpa judul kembar dalam 72 jam**: rotasi tidak memosting lagi judul yang Fanspage itu sendiri tayangkan kurang dari 72 jam lalu (`REPEAT_MIN_HOURS`). Pemenang yang hanya bisa mengulang judul seperti itu (variasinya habis) dilewati seperti pemenang yang ditahan. Bila semua pemenang dan cadangan terhalang, dipakai variasi segar dari subjek yang ditahan batas jaringan (melewati batas sekali lebih baik daripada poster yang sama lagi). Judul kembar baru dipakai bila memang tidak ada pilihan lain. Alasannya: 21 Des 2026 Strike Gold Archive memosting "How Deep Do Nuggets Hide?" pukul 01.00 dan 06.00 karena tiga besarnya ditahan dan cadangannya tidak punya variasi. Reach ulangan sebenarnya setara postingan pertama (median 1,02× vs 0,85×), tetapi poster yang sama dalam beberapa hari terlihat otomatis bagi pengikut. Ulangan setelah 72 jam tetap boleh. Variasi segar dan postingan di Fanspage lain tidak terpengaruh, dan draft tidak dihitung.
   * **Hanya reach yang menilai**, dan hanya dari postingan berumur **≥ 48 jam** (reach masih naik sehari-dua setelah tayang). Bobot = rata-rata reach topik dibanding rata-rata semua topik terukur di halaman itu; bila topik baru saja diposting ulang, angka terbarunya diberi porsi 70%.
   * **Penghasilan Monetisasi Konten (Desember 2026)**: pengikut keempat Fanspage mayoritas dari negara ber-CPM rendah (AS hanya 4–8%), jadi reach besar belum tentu menghasilkan. Pada sampel 21 Des, penghasilan per 1.000 tayangan berbeda sampai 70× antarpostingan, dan postingan 786 ribu views menghasilkan lebih kecil daripada yang 129 ribu.
     * **Pencatatan**: sinkron malam membaca perkiraan penghasilan tiap postingan (`monetization_approximate_earnings`, dalam dolar) selama **7 hari pertama**, karena penghasilan mengalir di hari ke-1 sampai ke-3. Postingan gaya baru yang lebih lama diisi bertahap, paling banyak 150 per malam. Pembacaan berhenti begitu kuota Page Insights terpakai 60%, supaya sinkron reach dan posting tidak ikut dibatasi. Tombol *Perbarui metrik* hanya membaca 7 hari terakhir. Field `microAmount` dari `content_monetization_earnings` berskala 1e-8 dolar, jadi tidak dipakai.
     * **Penilaian**: di Pengaturan, *Dasar Penilaian Pemenang* bisa diganti dari **Reach** (bawaan) ke **Penghasilan**. Penghasilan baru dipakai di Fanspage yang punya ≥30 postingan matang (≥72 jam) yang terbaca, dengan setidaknya separuhnya menghasilkan. Fanspage lain, misalnya yang tidak termonetisasi, tetap dinilai dari reach. Bila aktif, penghasilan per postingan (diredam ke median halaman, sama seperti reach) menentukan peringkat rotasi, pemimpin keluarga, uji silang, dan contoh judul untuk AI. Bobot topik tetap dari reach karena hanya memecah seri.
     * **Tampilan**: kartu *Penghasilan Monetisasi Konten* di tab Analitik menampilkan total 7/30 hari dan RPM, penghasilan per subjek, penghasilan per jam tayang (untuk menilai slot), dan peringkat pemenang menurut reach dan menurut penghasilan berdampingan, supaya bisa dibandingkan sebelum beralih. Riwayat dan kartu postingan juga menampilkan penghasilannya.
   * **Stok variasi**: tiap malam (setelah sinkron metrik pukul 03:00), pemenang rotasi #1–#3 **dan cadangan #4–#6** yang kehabisan variasi belum-tayang dibuatkan variasi baru oleh AI. Pertama kali tepat setelah Tahap Uji selesai. Prompt untuk cadangan tetap menyebut tiga besar sebagai pemenang halaman.
     * **Tidak menunggu topik baru terukur**: topik dasar yang masih menunggu metrik 48 jam tidak menahan stok, karena rotasi sudah memakai pemenang yang terukur. Sebelum 21 Des 2026 stok menunggu semuanya terukur. Setelah 5 topik baru ditambahkan, stok terhenti 3 malam, rotasi kehabisan variasi, dan judul yang sama tayang ulang di halaman yang sama (9 dari 49 postingan).
     * **Kepemilikan**: variasi itu **milik Fanspage asalnya** dan hanya dipakai di sana, kecuali sebagai uji kedua dalam uji silang.
   * Skor gabungan (shares ×4 + komentar ×3 + reaksi ×1,5 + reach ×0,05) tetap disimpan untuk riwayat, tetapi tidak lagi menentukan pilihan topik.
5. **Kurikulum Dasar & Evolusi Topik (Topik Dinamis)**:
   * **Topik seed adalah kurikulum dasar** (55 topik: 33 dari `docs/riset-topik-faq-prospector.md`, 7 topik perjalanan pemula dari perlengkapan trip pertama sampai serpihan pertama, 6 topik batuan pembawa emas yang ditambahkan Oktober 2026 karena paling banyak dikomentari audiens, 5 topik Desember 2026 — mineral pendamping emas, kedalaman nugget, bentuk nugget, meteorit, dan emas di lumut — dari subjek yang ramai komentar dan share di halaman emas lain, serta 4 topik dari 700 komentar audiens kita sendiri (21 Des 2026) — kit identifikasi batu rumahan, memastikan meteorit dan siapa pemiliknya, mitos gold scanner/long-range locator, dan cara mengayun coil rendah dan pelan. Dasarnya: 44% komentar berupa foto batu yang minta diidentifikasi, postingan meteorit paling ramai komentar dan share, di postingan detektor audiens kebanyakan menanyakan harga "mesin" (termasuk untuk berlian), dan detektoris berpengalaman mengkritik gambar coil yang terayun tinggi) — fondasi permanen yang selalu diajarkan. Topik dasar baru otomatis masuk ke database saat aplikasi start, lalu tiap Fanspage mengujinya sekali (Tahap Uji singkat) sebelum kembali ke Tahap Fokus. Seluruh isinya dikirim ke AI sebagai materi belajar setiap kali topik baru dirancang.
   * AI menulis **variasi dekat** (±90% sama: subjek & mekanisme sama, sudut baru) dari pemenang reach — lengkap dengan konsep geologi dan blueprint visualnya. Tombol evolusi manual di dashboard memakai pemenang 7 hari terakhir.
   * **Sudut cerita variasi** (sejak Des 2026): AI memilih satu sudut per variasi — *keputusan* (A vs B, "Which…?"), *mitos* (salah kaprah umum + koreksinya), *pertanyaan* besar ("Why/How deep…?"), atau *langkah* lapangan yang manfaatnya jelas — dan dua variasi dalam satu siklus memakai sudut berbeda. Alasannya: di keempat Fanspage, 60% variasi lama berupa langkah sempit ("Test the Wake Along the Boulder's Flank") dan hanya 15% yang tembus 3× median halaman, dibanding 39% judul mitos dan 22% judul keputusan/pertanyaan. Sudut yang dipilih tercatat di catatan asal topik ("Sudut: mitos").
   * **Contoh dari data**: prompt menyertakan hingga 4 judul variasi terkuat dan 4 terlemah dari **keluarga pemenang yang sama** di semua Fanspage (reach dibanding median halamannya, postingan gaya baru ≥48 jam, 60 hari terakhir), bila sudah ada minimal 8 postingan terukur. Contoh diambil per keluarga karena sudut yang menang berbeda antar subjek. Daftar judul yang tidak boleh diulang juga hanya berisi judul keluarga itu; pemeriksaan duplikat tetap mencakup semua judul. Pengaturannya: `EXAMPLE_WINDOW_DAYS`, `EXAMPLE_COUNT`, `EXAMPLE_MIN_POSTS` di `core/feedback_loop.py`.
   * Setiap topik turunan **wajib berakar ke satu topik dasar**. Bila AI menyebut materi dasar yang tidak ada, sistem mencocokkan sendiri berdasarkan kemiripan isi.
   * Topik dasar ditandai badge **DASAR** (permanen, tidak bisa dinonaktifkan, bobot minimal 0.8 agar fundamental tetap tayang). Topik turunan ditandai **TURUNAN**, bobot awal 1.4, bisa dinonaktifkan bila tidak perform.
   * Validasi otomatis menolak usulan yang duplikat atau tidak lengkap.
   * Bisa dijalankan manual kapan saja lewat tombol **"Buat Topik Baru dari Pemenang"** di tab Analitik.
6. **Mode Autopilot (Background Scheduler)**:
   * Sakelar On/Off untuk posting otomatis dan sinkronisasi metrik di latar belakang.
   * Jam posting diatur **per Fanspage** di tab Fanspage (`10:00,19:00`), dan tiap halaman menampilkan kapan jadwal berikutnya berjalan.
7. **Kesiapan Deploy via Dokploy**:
   * Dilengkapi `Dockerfile`, `docker-compose.yml`, dan volume persisten untuk database SQLite dan gambar yang di-generate.

---

## 💬 Balas Komentar Otomatis

Tab **Komentar** membalas komentar pengikut di **semua postingan** Fanspage, baik yang dibuat aplikasi ini maupun yang diposting manual, dengan gaya admin manusia: singkat, santai, **maksimal 2 kalimat**, mengikuti bahasa si pengomentar, tanpa hashtag atau tautan.

* **Per Fanspage**: sakelar nyala/mati, mode **Otomatis** (langsung terkirim) atau **Perlu persetujuan** (AI menyiapkan draft, Anda yang menekan kirim), dan batas balasan per jam (bawaan 20).
* Diperiksa **tiap 10 menit**, dengan jeda acak 15–45 detik antar balasan. Tombol *Periksa sekarang* menjalankannya seketika.
* **Komentar berfoto ikut dibalas**, termasuk yang hanya berisi foto. Penambang sering memamerkan batu temuannya, terutama di postingan batuan dan mineral. Foto diunduh dan ikut dikirim ke AI, yang menyebut satu ciri yang terlihat dan menyarankan satu uji (streak, magnet, dihancurkan lalu didulang, atau assay). AI **tidak pernah memastikan sebuah batu adalah emas atau menaksir nilainya** dari foto, dan melewati foto yang tidak berkaitan. Foto yang gagal diunduh dilewati. Di tab Komentar ada tautan *Lihat foto di komentar*.
* **Tidak dibalas**: komentar Fanspage sendiri, komentar yang sudah dibalas admin, stiker/GIF tanpa teks, komentar bertautan, spam/judi/kasar (diputuskan AI), dan komentar yang lebih lama dari 48 jam.
* **Sekali balas**: setiap komentar dikunci dengan ID uniknya, jadi tidak pernah dibalas dua kali walau pemeriksaan berjalan bersamaan.
* Balasan sebelumnya ikut diberikan ke AI agar kalimatnya tidak berulang.
* Memakai penyedia teks yang dipilih di Pengaturan (Gemini atau OpenAI).
* Saat Fanspage ditambahkan atau diverifikasi ulang, **User Token otomatis ditukar dengan Page Token**. User Token tidak bisa membalas atas nama Fanspage. Page ID juga disimpan dalam bentuk angka walau yang diketik username, agar komentar Fanspage sendiri dikenali.
* **Izin token yang dibutuhkan**: `pages_read_engagement`, `pages_read_user_content`, `pages_manage_engagement`. Bila kurang, pesan kesalahannya tampil di panel Balasan Otomatis.

## 📸 Posting ke Instagram

Di tab **Fanspage**, nyalakan **Juga posting ke Instagram** pada halaman yang punya akun Instagram, lalu klik **Simpan Preferensi**.

* **Satu kali generate untuk dua platform**: poster dan caption yang sama persis dengan Facebook dikirim ke Instagram, tanpa generate ulang dan tanpa biaya AI tambahan.
* Pengiriman ke Instagram berlangsung beberapa menit setelah postingan tayang di Facebook (dicek tiap 5 menit, jadi tetap jalan setelah restart). Hanya postingan yang tayang **setelah** fitur dinyalakan yang dikirim.
* **Syarat**:
  * akun Instagram **Profesional** (Bisnis atau Kreator) yang **terhubung** ke Fanspage;
  * Page Access Token berizin `instagram_basic` dan `instagram_content_publish`;
  * aplikasi bisa diakses lewat **domain HTTPS**, karena Instagram mengunduh poster dari alamat publik aplikasi. Buka dashboard sekali lewat domain itu, atau isi `PUBLIC_BASE_URL`.
* Poster tetap terkunci login. Instagram mendapat link acak khusus satu poster yang kedaluwarsa sendiri.
* Poster 4:5 dan 1:1 (Gemini maupun OpenAI `gpt-image-2` ke atas) dikirim apa adanya. Hanya poster lama 3:4 atau kanvas 2:3 dari model OpenAI lama yang diberi bingkai menjadi 4:5, tidak pernah dipotong.
* Bila gagal, dicoba lagi sampai 3 kali dan dikirim email peringatan. Bila koneksi terputus saat menayangkan, tidak dicoba ulang supaya tidak tayang dua kali.
* Link Instagram tampil di Studio, beranda, dan Riwayat.

## 🧵 Posting ke Threads

Di tab **Fanspage**, buka **Hubungkan akun Threads**, tempel Access Token Threads, klik **Hubungkan**, lalu nyalakan **Juga posting ke Threads** dan klik **Simpan Preferensi**.

* **Poster sama, caption jadi utas**: Threads membatasi 500 karakter per postingan. Poster dikirim bersama awal caption, sisanya menyusul sebagai balasan berantai di bawahnya. Caption dipecah di batas paragraf, lalu baris, kalimat, dan kata, tidak pernah di tengah kata. Tidak ada generate ulang dan tidak ada biaya AI tambahan.
* **Satu tag**: Threads hanya memakai satu tag per postingan. Hashtag pertama dari baris hashtag di akhir caption ditaruh di postingan utama, sisanya tidak ikut.
* Seperti Instagram: dicek tiap 5 menit, hanya postingan yang tayang **setelah** fitur dinyalakan, poster diambil Threads lewat link acak yang kedaluwarsa sendiri (perlu domain HTTPS / `PUBLIC_BASE_URL`).
* **Token Threads berbeda dari Page Access Token**. Buat Meta App dengan use case **Access the Threads API**, beri izin `threads_basic` dan `threads_content_publish`, tambahkan akun Threads sebagai *Threads Tester* (terima undangannya di Threads: Pengaturan → Akun → Izin situs web), lalu buat tokennya dari *User Token Generator* di dashboard aplikasi.
* Token **long-lived berlaku 60 hari** dan **diperpanjang otomatis** tiap 7 hari. Bila yang ditempel token pendek (1 jam), isi `THREADS_APP_SECRET` (App Secret aplikasi Meta tersebut) agar aplikasi menukarnya menjadi token 60 hari saat disimpan.
* Bila satu balasan gagal, utas dilanjutkan pada percobaan berikutnya di bawah bagian terakhir yang sudah tayang. Poster tidak pernah dikirim ulang. Maksimal 3 kali percobaan, dengan email peringatan. Bila koneksi terputus saat menayangkan, tidak dicoba ulang supaya tidak tayang dua kali.
* Link Threads tampil di Studio, beranda, dan Riwayat.

## 🔗 Komentar Promosi Pertama

Di tab **Fanspage**, tiap halaman bisa mengaktifkan **Komentar promosi pertama**. Isi alamat web (misalnya `https://firstflake.com/`), dan boleh juga deskripsi singkat isi webnya, lalu klik **Simpan Preferensi**.

* Beberapa menit setelah postingan tayang (minimal 2 menit, dicek tiap 5 menit), Fanspage mengomentari postingan itu sendiri dengan **satu** kalimat ajakan berisi link tersebut.
* Kalimatnya ditulis AI dan disesuaikan dengan topik postingan serta bahasa Fanspage. Kalimat dibandingkan dengan 12 komentar promosi terakhir. Bila terlalu mirip, AI diminta menulis ulang, dan bila tetap mirip dipakai kalimat cadangan yang berbeda.
* Hanya berlaku untuk postingan yang dibuat aplikasi ini dan tayang dalam 24 jam terakhir, maksimal satu komentar per postingan. Bila gagal, dicoba lagi sampai 3 kali.
* Bila koneksi terputus saat mengirim, postingan itu tidak dicoba ulang, supaya tidak ada komentar ganda.
* Komentar Fanspage sendiri tidak dibalas oleh fitur Balas Komentar Otomatis.
* Butuh izin token `pages_manage_engagement` (sama dengan balas komentar).

## 🚀 Cara Menjalankan Lokal di Windows

1. **Jalankan via Script Otomatis**:
   * Cukup klik ganda file **`run.bat`**.
   * Script akan menyalakan server lokal dan otomatis membuka browser Anda ke `http://127.0.0.1:8000`.

2. **Atau Jalankan via Terminal (PowerShell / Command Prompt)**:
   ```bash
   python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
   ```
   Buka browser di: `http://127.0.0.1:8000`.

3. **Login**: semua halaman dan API butuh login. Akun dibuat (atau password-nya diganti) dari terminal:
   ```bash
   python scripts/atur_login.py email@anda.com
   ```
   Password diketik tersembunyi dan hanya disimpan sebagai hash. Setelah masuk, password juga bisa diganti dari kartu **Akun Login** di tab Pengaturan — perangkat lain otomatis ikut keluar.

---

## 🧪 Menjalankan Tes

```bash
pip install -r requirements-dev.txt
pytest
```

Suite ini berjalan di database dan folder gambar sementara — `data/autoposter.db` milik Anda **tidak pernah tersentuh**. Seluruh panggilan ke Gemini dan Facebook digantikan tiruan, jadi tes jalan tanpa API key, tanpa kuota, dan tanpa internet.

| Berkas | Cakupan |
|---|---|
| `test_pages.py` | Manajemen Fanspage: pendaftaran, verifikasi, token termask, preferensi per halaman, penghapusan |
| `test_learning.py` | Pembelajaran adaptif: pemisahan antar-halaman, cold start netral, bobot relatif, lantai & batas |
| `test_publishing.py` | Generate & publish: caption yang benar, draft yatim, rasio poster, pembersihan berkas |
| `test_topic_evolution.py` | Evolusi topik: kurikulum dasar sebagai materi belajar, penautan akar, penolakan duplikat |
| `test_sudut_variasi.py` | Sudut cerita variasi AI, contoh judul terkuat/terlemah per keluarga, daftar judul keluarga |
| `test_stok_dan_ulangan.py` | Stok variasi tanpa menunggu topik baru terukur, stok cadangan #4–#6, tanpa judul kembar di halaman yang sama dalam 72 jam |
| `test_topik_komentar.py` | Empat topik dasar dari komentar audiens: terpasang di database yang berjalan, jenis poster, isi yang menjawab komentar, coil digambar rendah, tidak tertahan batas jaringan topik detektor |
| `test_penghasilan.py` | Penghasilan per postingan: pembacaan dalam dolar, 7 hari pertama + backfill bertahap, berhenti di batas kuota, dasar penilaian reach/penghasilan per halaman, kartu Analitik, migrasi kolom |
| `test_poster_pertanyaan.py` | Format bertanya ke pembaca: mulai 29 Des 2026 WIB, giliran 1 dari 4 per halaman, poster pertanyaan vs jajak, caption ditutup pertanyaan, alat skala spesimen, format dicatat dan dipertahankan saat caption dibuat ulang, penghasilan & komentar per format, migrasi kolom |
| `test_scheduler.py` | Jadwal per halaman, gerbang token, parsing jam, job autopilot |
| `test_metrics_and_api.py` | Batas sinkronisasi metrik, kebocoran rahasia, penanda UTC |
| `test_migrations.py` | Upgrade database lama tanpa kehilangan data |
| `test_drafts_ui.py` | Simpan draft, penguncian postingan tayang, filter riwayat |
| `test_audit_regresi.py` | Publish bersamaan, pemulihan status macet, pemenang tunggal, konsistensi kartu pemenang |
| `test_openai.py` | Kunci OpenAI tersamar, pemilihan penyedia per peran (termasuk campuran), klien REST OpenAI, ukuran kanvas |
| `test_comment_reply.py` | Komentar mana yang dibalas, mode otomatis/persetujuan, sekali balas (termasuk kirim bersamaan), batas per jam, izin token, kealamian & batas 2 kalimat |

Tiap tes yang menyandang komentar `Regresi:` mengunci bug yang pernah benar-benar terjadi, supaya tidak kembali.

### Skrip audit (folder `scripts/`)

Dijalankan manual saat ingin memeriksa perilaku jangka panjang. Semuanya memakai database sementara.

```bash
python scripts/benchmark_skala.py        # waktu respons dengan setahun data
python scripts/simulasi_konvergensi.py   # 20 minggu siklus pembelajaran
python scripts/uji_konkurensi.py         # beberapa halaman posting bersamaan
python scripts/uji_pemulihan.py          # gagal di tengah jalan + backup/restore
```

Balas komentar tidak jalan? Jalankan diagnosa ini di server (di Dokploy: `python /app/scripts/cek_balas_komentar.py`). Skrip ini memakai database asli, tetapi tidak mengirim balasan apa pun:

```bash
python scripts/cek_balas_komentar.py --uji-ai
```

Skrip ini menampilkan untuk tiap Fanspage:

* sakelar dan mode balasan;
* error terakhir;
* jenis token (Page Token atau User Token) dan izinnya;
* alasan setiap komentar terbaru dibalas atau dilewati.

---

## 💾 Backup

**Otomatis:** tiap malam pukul 03:30 aplikasi menyalin database (kredensial, riwayat,
pembelajaran topik) ke `backups/autoposter-YYYYMMDD-HHMMSS.db.gz`. Salinan dibuat dengan
API backup SQLite (aman walau aplikasi sedang berjalan), dicek integritasnya, dikompres,
dan disimpan **14 hari**. Di Docker folder ini volume tersendiri (`autoposter_backups`),
terpisah dari volume database. Bila VPS mati saat jadwal backup, backup dibuat begitu
aplikasi menyala lagi. Backup yang gagal dikirim sebagai notifikasi email.

Di tab **Pengaturan > Backup Database** ada tombol **Backup Sekarang** dan tautan unduh
tiap backup — unduh sesekali ke komputer Anda sebagai salinan di luar VPS. Isinya memuat
API key & token, jadi simpan di tempat aman.

**Memulihkan** (aplikasi dihentikan dulu):

```bash
gunzip -c autoposter-20261002-033000.db.gz > data/autoposter.db
rm -f data/autoposter.db-wal data/autoposter.db-shm
```

Di Docker: hentikan service, salin hasil `gunzip` ke volume `autoposter_data`
sebagai `autoposter.db`, lalu jalankan lagi. Poster di `storage/` tidak ikut dibackup
(hanya gambar; bisa dirender ulang dari prompt tersimpan).

## 📧 Notifikasi Email

Tab **Pengaturan > 4. Notifikasi Email**. Aplikasi mengirim email bila:

- penyedia AI menolak akun (kredit/kuota habis atau kunci ditolak): satu email untuk seluruh jaringan, menyebut apakah cadangan penyedia lain sedang dipakai,
- posting otomatis gagal (penyedia utama dan cadangannya sama-sama gagal, layanan AI tetap gangguan setelah 1 jam dicoba ulang, Facebook menolak, atau Facebook tetap tidak bisa dihubungi setelah 1 jam dicoba ulang),
- token Fanspage tidak berlaku (dicek tiap malam saat sinkron metrik),
- API key AI kosong saat jadwal posting tiba,
- balas komentar otomatis terhenti, atau sinkron metrik / evolusi topik / backup gagal.

Masalah yang sama dikirim paling sering sekali per beberapa jam agar inbox tidak banjir.
Untuk Gmail: aktifkan Verifikasi 2 Langkah, buat **App Password** di
<https://myaccount.google.com/apppasswords>, isi email Gmail pengirim + App Password,
lalu klik **Simpan & Kirim Email Uji**. Email tujuan kosong = email login dashboard.

---

## 🐳 Cara Deploy di Dokploy (VPS)

Repository ini siap di-deploy ke **Dokploy** sebagai *Application* (Dockerfile):

1. **Buat Aplikasi Baru**: *Project* → **Create Service** → **Application**.
2. **Source**: pilih **GitHub** (atau *Git* dengan URL `https://github.com/aburasyidalfatih/goldgenv2.git`), branch `main`.
3. **Build Type**: **Dockerfile** (path `Dockerfile`, context `.`).
4. **Environment** (tab *Environment*, lihat `.env.example`):
   ```env
   AUTOPOSTER_ADMIN_EMAIL=email@anda.com
   AUTOPOSTER_ADMIN_PASSWORD=password-awal-yang-panjang
   SCHEDULER_TIMEZONE=Asia/Jakarta
   ```
   Akun login dibuat otomatis saat start pertama **hanya bila database belum punya akun**. Setelah berhasil login, hapus `AUTOPOSTER_ADMIN_PASSWORD` dari Dokploy dan ganti password lewat **Pengaturan → Akun Login**.
   `SCHEDULER_TIMEZONE` menentukan zona waktu jam posting Autopilot (default `Asia/Jakarta`).
5. **PENTING — Volume persisten** (tab *Advanced* → *Volumes/Mounts*), supaya database & poster tidak hilang saat redeploy:
   * Volume Mount `autoposter_data` → Mount Path `/app/data`
   * Volume Mount `autoposter_storage` → Mount Path `/app/storage`
6. **Domain** (tab *Domains*): isi domain Anda, **Container Port `8000`**, aktifkan **HTTPS** (Let's Encrypt).
7. **Deploy**. Health check `/healthz` sudah ada di Dockerfile; cookie login otomatis bertanda `Secure` lewat HTTPS.

Catatan:
* Jalankan **satu replika saja**. Scheduler Autopilot berjalan di dalam proses aplikasi dan database-nya SQLite — dua replika berarti posting ganda.
* Alternatif: tipe **Docker Compose** memakai `docker-compose.yml` di repo ini (volume & environment sudah didefinisikan; atur domain ke port `8000`).
* Ingin memindahkan data lokal (API key, Fanspage, riwayat postingan)? Hentikan aplikasi lokal, lalu salin `data/autoposter.db` ke volume `/app/data` di server sebelum start pertama. Jika tidak, cukup isi ulang pengaturan dari dashboard.
* Build macet di `pip install` dengan *Read timed out* ke `pypi.org`? Sebagian penyedia VPS tidak bisa merutekan ke sebagian jaringan Fastly (CDN PyPI). Cek dari VPS: `curl -sS -o /dev/null -w "%{http_code}
" --max-time 15 --resolve pypi.org:443:199.232.192.223 https://pypi.org/simple/`; bila `200`, isi Environment Dokploy dengan `PYPI_HOST_OVERRIDE=pypi.org:199.232.192.223` dan `PYPI_FILES_HOST_OVERRIDE=files.pythonhosted.org:199.232.192.223`, lalu Deploy ulang. Paket tetap dari PyPI resmi dengan TLS terverifikasi.
* Lupa password? Dari terminal container di Dokploy: `python /app/scripts/atur_login.py email@anda.com` (terminal Dokploy terbuka di `/`, jadi pakai path lengkap), lalu **Restart** service bila login sedang terkunci karena terlalu banyak percobaan gagal.

---

## ⚙️ Konfigurasi Lanjutan (Environment Variables)

| Variable | Default | Fungsi |
|---|---|---|
| `SCHEDULER_TIMEZONE` | `Asia/Jakarta` | Zona waktu yang dipakai Autopilot saat membaca jam posting (`auto_post_times`). |
| `AUTOPOSTER_ADMIN_EMAIL` / `AUTOPOSTER_ADMIN_PASSWORD` | — | Membuat akun login pertama saat start, hanya bila belum ada akun. |
| `FORWARDED_ALLOW_IPS` | `*` (di Dockerfile) | Proxy yang dipercaya untuk header `X-Forwarded-*` (Traefik Dokploy). |
| `FB_GRAPH_API_VERSION` | `v25.0` | Versi Facebook Graph API. Ganti bila Meta men-sunset versi ini. |
| `AUTOPOSTER_DATA_DIR` | `./data` | Lokasi database SQLite. Dipakai suite tes agar tidak menyentuh data asli. |
| `AUTOPOSTER_STORAGE_DIR` | `./storage` | Lokasi poster hasil generate. |
| `AUTOPOSTER_BACKUP_DIR` | `./backups` | Lokasi backup database harian. |
| `PUBLIC_BASE_URL` | — | Alamat HTTPS publik aplikasi (mis. `https://autoposter.domainanda.com`), tempat Instagram mengunduh poster. Bila kosong, dipakai alamat terakhir tempat dashboard dibuka lewat HTTPS. |

Pengaturan evolusi topik (`auto_topic_evolution`, `topic_window_days`, `max_new_topics_per_cycle`) diatur dari tab **Pengaturan**, bukan environment variable.

**Catatan soal data metrik:** tabel metrik menyimpan *snapshot terakhir* per postingan, bukan riwayat harian. Jadi "7 hari terakhir" berarti *postingan yang tayang dalam 7 hari terakhir beserta angkanya saat ini* — bukan jumlah tayangan yang terjadi persis dalam rentang itu.

Jam posting Autopilot diatur per Fanspage di tab **Fanspage** (format `HH:MM,HH:MM`, default `10:00,19:00`) dan jadwal cron langsung dibangun ulang begitu pengaturan disimpan.

**Migrasi otomatis:** bila sebelumnya Anda sudah mengisi satu Fanspage di tab Pengaturan, konfigurasi itu dipindahkan sendiri ke tabel `facebook_pages` saat aplikasi pertama kali dijalankan, lengkap dengan seluruh riwayat postingannya — tidak ada yang perlu diisi ulang.

Aset front-end berada di `static/vendor/` (Alpine 3.14.9, FontAwesome 6.4.0) dan `static/css/tailwind.css`. File `tailwind.css` (±31 KB) adalah **hasil build Tailwind 3.4.16** dari kelas yang dipakai di `templates/` dan `static/js/app.js`. Dulu dipakai *runtime compiler* 451 KB yang menyusun CSS di browser setiap halaman dibuka. Server tidak butuh Node.js, karena file hasil build ikut di-commit.

**Setelah menambah atau mengubah kelas Tailwind** di template atau `app.js`, build ulang lalu commit hasilnya:

```bash
npm install          # sekali saja
npm run build:css
```

Bila build ulang terlupa, kelas baru akan tampil tanpa gaya. Tes `tests/test_tailwind_css.py` akan gagal dan mengingatkan; tes ini dilewati bila `npm install` belum dijalankan.

## ⚠️ Catatan Keamanan

Dashboard, API, dan poster hasil generate hanya bisa dibuka setelah login. Password disimpan sebagai hash PBKDF2, sesi berupa cookie HttpOnly (berlaku 30 hari) yang berakhir saat keluar atau saat password diganti, dan login gagal dibatasi (5 kali per IP, 20 kali per email dari IP mana pun) dengan kunci 15 menit. Pakai password yang panjang — terutama bila di-deploy ke domain publik. API key dan Page Access Token tidak pernah dikirim balik ke browser dalam bentuk asli (hanya ditampilkan sebagai `••••••••••••`). Jangan pernah commit folder `data/` ke Git — di situlah kredensial disimpan (sudah dicegah lewat `.gitignore`).

---

## 📖 Panduan Penggunaan Pertama Kali

1. Buka tab **Pengaturan**:
   * Pilih **penyedia naskah** dan **penyedia gambar** (Gemini atau OpenAI).
   * Masukkan API Key penyedia yang dipilih, lalu klik **"Uji Koneksi Gemini API"** atau **"Uji Koneksi OpenAI API"** (uji OpenAI hanya memeriksa kunci dan ketersediaan model, tanpa memakai token).
   * Masukkan **Facebook Page ID** dan **Page Access Token**, lalu klik tombol **"Verifikasi & Deteksi Fanspage"**. Sistem akan otomatis menampilkan nama dan avatar Fanspage Anda.
   * Klik **"Simpan Seluruh Pengaturan"**.
2. Masuk ke tab **Studio**:
   * Pilih topik atau biarkan pada opsi *Auto-Select by AI*.
   * Klik **"Generate Konten Baru"**.
   * AI akan merumuskan naskah dan merender poster infografis penampang sungai ala panduan lapangan.
   * Anda bisa mengedit caption jika diperlukan, lalu klik **"Publish ke Fanspage Facebook Sekarang"**.
3. Masuk ke tab **Analitik & Feedback**:
   * Klik **"Refresh Metrik Facebook"** untuk menarik data likes, comments, shares, dan reach dari postingan yang sudah tayang.
   * Klik **"Hitung Ulang Bobot Sekarang"** untuk melihat topik apa yang paling diminati audiens Anda.
