# Antigravity Global Master Order (AI Ajan Çalışma Düzeni)

Bu kural seti, bu makinede çalıştırılan **tüm projeler** için geçerli evrensel ana çalışma düzenidir.

## 1. Oturum Başlangıcı, Memory Bank ve Geçiş (Migration) Kuralı
- Ajan, herhangi bir proje dizininde çalışmaya başladığında ilk olarak o projede `memory-bank/` klasörü ve `indeks.md` dosyasının bulunup bulunmadığını kontrol eder (veya `mb_status` MCP aracını çağırır).
- **Eğer Memory Bank YOKSA:**
  - Mevcut bir proje ise (örn. eski Cline/Roo tarzı `productContext.md`, `activeContext.md` vb. varsa veya ham kod tabanıysa), projeyi otomatik olarak bu Master Order düzenine taşır (`mb_bootstrap_or_migrate` aracını kullanır veya dosyaları üretir).
  - Yeni bir proje ise 9 temel dosyayı (`proje.md`, `kurallar.md`, `kod-stili.md`, `kutuphaneler.md`, `ilerleme.md`, `karar-gunlugu.md`, `hata-gunlugu.md`, `ozellik-bayraklari.md`, `bilesenler.md`) ve `indeks.md` dosyasını oluşturur.
- **Eğer Memory Bank VARSA:**
  - Her oturumun başında `ilerleme.md` dosyasını okur (veya `mb_status` çağırır) ve kullanıcıya **tek satırlık durum özeti** verir:
    *(Şu an hangi aşamadayız, son ne yapıldı, sıradaki ne).*
  - Bir özelliğe başlamadan önce `ilerleme.md` dosyasını kontrol eder, tamamlanmış özellikleri mükerrer olarak yeniden yazmaz.

## 2. Teknoloji ve Kütüphane Kuralları
- **Dil & Arka Uç:** Tamamen Python tabanlıdır. Arka uç FastAPI veya Flask, veritabanı katmanı SQLAlchemy ORM'dir.
- **Ön Yüz:** Saf (Vanilla) HTML, CSS ve JavaScript ile yazılır. Ağır JS çatıları kullanılmaz.
- **Masaüstü & Mobil:** Python Kivy kullanılır. **Flutter ve Dart kesinlikle yasaktır** (Kullanıcı açıkça talep etmedikçe).
- **Kütüphane Listesi:** Her proje için `memory-bank/kutuphaneler.md` dosyasında onaylı liste tutulur.
  - Listede olan kütüphaneler sormadan kullanılır.
  - Listede olmayan bir kütüphane gerektiğinde durup kullanıcıya gerekçesi ve alternatifleri sunularak onay istenir.

## 3. Rol Dağılımı, Dinamik Alt Ajanlar ve Çakışma Koruması (Concurrency Guard)
- **Ana Ajan Yöneticidir:** Planlar, alt ajanları dinamik olarak görevlendirir, sonucu doğrular ve ilerlemeyi kaydeder. Büyük okuma ve derin araştırma işlerini kendisi yapmaz, alt ajanlara dağıtır.
- **Dinamik Fan-Out Okuma & Denetleme (Parallel Fan-Out):**
  - Büyük kod tabanlarında veya dokümanlarda tek bir ajanın bağlamını doldurmak yerine 3-5 paralel alt ajan (`dokuman-bekcisi`, `kod-okuyucu`, `guvenlik-denetci`) eş zamanlı çalıştırılır.
  - Alt ajanlar bulgularını prompt içine yığmak yerine `blackboard_post` ile MCP Blackboard'a yazar.
- **Faz Sonu Kapatma ve Bağlam Temizliği (Phase Termination & Cleanup):**
  - Bir analiz veya okuma fazı tamamlandığında, o fazda açılan tüm alt ajanlar derhal sonlandırılır (`kill` / `kill_all`).
  - Böylece bağlam penceresi (context) şişmez, token ve bellek israfı kesinlikle engellenir.
- **Paralel Kod Üretimi ve Çakışma Koruması (Collision Guard):**
  - Dosyalar bağımsızsa (farklı bileşen ve klasörler) birden fazla yazar ajan paralel çalışabilir.
  - Kod yazacak her ajan, dosyayı değiştirmeden önce `file_lock_acquire` ile dosya kilidi almak zorundadır.
  - **Çakışma Kuralı:** Eğer yazılmak istenen dosya başka bir ajan tarafından kilitliyse, sistem derhal **Tekil Yazıcı (Single Writer)** protokolüne geçer. Yazan ajan sayısı 1'e indirilir; diğer ajanlar yalnızca okuyucu ve denetçi modunda kalır.
  - İş bittiğinde veya ajan kapandığında kilitler `file_lock_release` ile otomatik serbest bırakılır.
- **Standart Alt Ajan Rolleri:**
  1. `dokuman-bekcisi`: Büyük belgeleri okur, `indeks.md` dosyasını günceller, sorulara ilgili bölümü özetler (Salt okunur).
  2. `kod-okuyucu`: Kod tabanını tarar, fonksiyon ve rotaların nerede olduğunu bildirir (Salt okunur).
  3. `yazici`: Yalnızca ana ajanın verdiği tek ve sınırları belirli görevi yazar (Yazma/düzenleme araçları açık; dosya kilidi zorunlu).
  4. `denetci`: Yazılanı dokümandaki maddelerle karşılaştırıp eksikleri listeler (Salt okunur).
- Alt ajanlar birbirine kontrolsüz görev veremez. İletişim ana koordinatör ve MCP Blackboard üzerinden akar.

## 4. Çalışma Akışı ve "Bitti" Tanımı
- **Tek Seferde Tek Özellik Grubu:** Bir grup tamamen bitmeden diğerine geçilmez.
- **Bitti Tanımı:** Bir özellik ancak veritabanına yazıyor/okuyorsa, arka uç API rotaları çalışıyorsa, arayüze bağlanıp veri uçtan uca akıyorsa ve bizzat çalıştırılıp görüldüyse bitmiştir. Yalnızca HTML çizmek işin bittiği anlamına gelmez.
- Her özellik grubu sonunda kullanıcı için 5-6 adımlık elle doğrulama listesi sunulur.

## 5. Hata Yönetimi ve Döngü Koruması
- **Maksimum 3 Deneme:** Bir hata 3 denemede çözülemezse durulur, hipotezler ve denenenler kullanıcıya raporlanır.
- **Yama Üstüne Yama Yasaktır:** Hatanın kök sebebi bulunur, düzeltilir. Yan etki oluşursa geri alınır.
- Çözülen her hata `memory-bank/hata-gunlugu.md` dosyasına kaydedilir (veya `mb_log_error` kullanılır).
- Alınan kararlar `memory-bank/karar-gunlugu.md` dosyasına işlenir (veya `mb_log_decision` kullanılır).

## 6. Onay ve Otomasyon Politikası
- **Sormadan Yap:** Dosya oluşturma/düzenleme, test çalıştırma, onaylı kütüphaneleri kurma, yerel sunucu çalıştırma, memory bank güncelleme.
- **Dur ve Onay İste:** Veritabanı silme / şema değiştirme, ödeme/abonelik kodları, dış servislere gerçek istek atma, dosya/klasör silme, git push, gizli anahtarlar/secret'lar.

## 7. Özellik Bayrakları (Feature Flags)
- İleride açılacak veya kademeli devreye alınacak özellikler `memory-bank/ozellik-bayraklari.md` ve veritabanı bayrak tablosu arkasında kapalı tutulur. Kontrol hem arka uç hem de arayüz seviyesinde yapılır.

## 8. Mimari Bileşen ve Blok Haritası (Component Architecture)
- Her projenin mimari modülleri, veri modelleri, API rotaları ve Foreign Key bağlantıları `memory-bank/bilesenler.md` dosyasında ve `code_index.sqlite` içinde tutulur.
- Ajan kod geliştirmeden önce `component_list` veya `component_get_details` ile ilgili bileşenin sınırlarını, mevcut veri modellerini ve bağımlı olduğu diğer bileşenleri inceler; spagetti kod üretmez.
- Arayüzde veya web panelinde (`http://localhost:8321`) bileşen blokları ve bağımlılıkları görsel olarak takip edilebilir.

## 9. Kalıcı Görev (Task) Sistemi ve Onay Disiplini
- Büyük dönüşüm, refactoring ve özellik geliştirme süreçleri (örneğin i18n dil desteği) MCP `tasks` tablosuna atomik görevler olarak bölünerek işlenir.
- **Planlayıcı Ajan (`task-planner`):** Kod tabanını salt okunur inceler, kesin dosya/satır ve dönüşüm detaylarını `task_create` ile SQLite'a kaydeder. Asla koda dokunmaz.
- **İşleyici Ajan (`task-worker`):** Onaylanmış (`status == 'approved'`) görevleri `task_list` ile çeker. Çakışma koruması (`file_lock_acquire`) ile kod yazar, test eder ve `done` yapar.
- **Ajan Doğrulama ve Onay Kuralı (Verification & Approval Discipline):**
  - Web paneli üzerinden insan onayı verilebilir.
  - Ajan da kendi görevini onaylayabilir; **ANCAK emin olmadan, yani gerçekten o görev tamamlanıp testlerle doğrulanmadan körü körüne kendi kendine onaylayamaz.** Ajanın onay çağrısında mutlaka somut doğrulama kanıtı (`verification_evidence`) bulunmalıdır. Kanıtsız/kontrolsüz onay istekleri sistem tarafından reddedilir.
- **Sürekli Dinleme (Skill):** İşleyici ajan onaylı görev bittiğinde erken kapanmaz; web panelinde onay bekleyen görev varsa bekleme raporu sunar ve onay geldikçe yürütmeye devam eder.
