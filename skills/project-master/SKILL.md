---
name: project-master
description: >-
  Use this skill to bootstrap a new project or migrate an existing project into the Master Order structure, orchestrate subagents, manage documentation indexes, and enforce full-stack verification.
---

# Project Master: Proje Başlatma, Geçiş ve Yönetim Rehberi

Bu beceri, yeni bir projeye başlarken veya var olan bir projeyi Master Order düzenine geçirirken uygulanır.

## 1. Yeni Proje veya Mevcut Projeyi Bu Düzene Taşıma (Migration)
1. Proje kök dizininde `mb_status` çalıştırın.
2. Eğer projede eski formatta dokümanlar veya bellek dosyaları varsa (örneğin Cline/Roo tarzı `activeContext.md`, `productContext.md`, `progress.md`), `mb_bootstrap_or_migrate` aracını çalıştırın.
3. Bu araç:
   - Eski içerikleri `proje.md`, `ilerleme.md`, `karar-gunlugu.md` dosyalarına aktarır.
   - Eksik olan tüm şablonları (`kod-stili.md`, `kutuphaneler.md`, `ozellik-bayraklari.md`) oluşturur.
   - `indeks.md` ve `dokumantasyon/` dizinini kurar.
   - `ajanlar/` dizininde 4 standart alt ajanın görev dokümanlarını hazırlar.
   - `.agents/rules/master-kurallar.md` ve `GEMINI.md` dosyalarını bağlar.

## 2. Alt Ajan Koordinasyon Prosedürü
Büyük okuma işleri ve spesifik roller alt ajanlara devredilir:
- **Büyük Doküman İnceleme:** `dokuman-bekcisi` alt ajanına verilir. İlgili bölümü özetletir ve `indeks.md` üzerinden nokta atışı yönlendirir.
- **Kod Tabanı Araştırması:** `kod-okuyucu` alt ajanına verilir. Fonksiyonların, modellerin nerede olduğunu bulur, ana ajana raporlar.
- **Kod Geliştirme:** `yazici` alt ajanına sınırları kesin olarak belirlenmiş tek bir görev olarak verilir.
- **Denetim ve QA:** `denetci` alt ajanına verilir. Kodun dokümantasyondaki isterlerle tam örtüştüğünü doğrular.

## 3. Özellik Geliştirme Akışı
1. `mb_read_section("ilerleme")` ile sıradaki işi belirleyin.
2. `doc_index_search` ile ilgili teknik isterleri inceleyin.
3. Kısa bir uygulama planı hazırlayın (Neler yapılacak, neler yapılmayacak).
4. `yazici` alt ajanı ile kodu yazın.
5. Uçtan uca çalıştırın:
   - Veritabanı modelleri oluştu mu?
   - API yanıt veriyor mu?
   - Ön yüz (saf HTML/CSS/JS) API'ye bağlandı mı?
   - Tarayıcıda bizzat açılıp ekran çıktısı alındı mı?
6. `denetci` ile kontrol edin.
7. `mb_update_progress` ile ilerlemeyi kaydedin.
8. Kullanıcı için 5-6 adımlık elle doğrulama listesi oluşturun.
