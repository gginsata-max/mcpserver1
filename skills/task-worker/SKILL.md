---
name: task-worker
description: İşleyici ajanın (task-worker) onaylı görevleri MCP SQLite üzerinden sırayla alıp işlemesini, dosya kilidiyle (collision guard) çakışmasız kod yazmasını, doğrulamasını ve onay bekleyen görevler varken erken durmaksızın bekleme döngüsünde kalmasını sağlayan yürütme becerisi.
---

# Task-Worker: Kesintisiz Görev Yürütme ve Bekleme Becerisi

Bu beceri, **İşleyici Ajanın (`task-worker`)** disiplinli, onay odaklı ve kesintisiz çalışmasını garanti eder. Ajan, kontrolsüzce tüm koda saldırmak yerine, yalnızca insan yöneticinin web panelinden onayladığı (`approved`) atomik görevleri sırayla işler.

---

## 1. Temel İlkeler ve Katı Sınırlar

1. **Yalnızca Onaylı Görevler:** İşleyici ajan `status == 'approved'` olmayan hiçbir görevi işleme alamaz.
2. **Kendi Görevini Onaylama Disiplini:** Ajan da kendi görevini onaylayabilir; **ANCAK emin olmadan, yani gerçekten o görev tamamlanıp testlerle doğrulanmadan körü körüne kendi kendine onaylayamaz.** Onay verirken mutlaka somut doğrulama kanıtı (`verification_evidence`) belirtmelidir.
3. **Çakışma Koruması (Collision Guard):** Kodu değiştirmeden önce `file_lock_acquire` ile dosya kilidi alınır, iş bitince `file_lock_release` yapılır.
4. **Erken Durmama (Persistent Polling):** İşlenecek onaylı görev kalmadığında, eğer web panelinde onay bekleyen (`proposed` / `requires_approval`) görevler varsa ajan sonlanmaz; durumu raporlar ve periyodik olarak yoklamaya devam eder.

---

## 2. Görev Yürütme Yaşam Döngüsü

```mermaid
flowchart TD
    A[task_list status=approved] --> B{Onaylı Görev Var mı?}
    B -->|Evet| C[İlk Görevi Seç: task_update in_progress]
    C --> D[file_lock_acquire Dosya Kilidi Al]
    D --> E[Kodu Düzenle & Testleri Koş]
    E --> F[task_update: status=done, progress=100]
    F --> G[file_lock_release Kilidi Bırak]
    G --> A
    B -->|Hayır| H[task_summary Kontrol Et]
    H --> I{Onay Bekleyen Var mı?}
    I -->|Evet| J[Raporla: Web Panelinde Onay Bekleniyor]
    J --> K[Periyodik Yoklama & Dinleme Döngüsü]
    K --> A
    I -->|Hayır| L[Tüm Görevler Tamamlandı Raporu]
```

---

## 3. Adım Adım Protokol

### Adım 1: Onaylı Görevleri Sorgula
```python
# MCP Aracı:
task_list(status="approved")
```
- Dönen görev listesinden sıradaki görevi seç.
- Eğer `depends_on` alanı doluysa, bağımlı olduğu görevin `done` olup olmadığını kontrol et.

### Adım 2: Görevi Üzerine Al ve Kilitle
```python
task_update(task_id="task_xxx", status="in_progress", progress=10)
file_lock_acquire(file_path="src/components/Login.vue", agent_id="worker-1", lock_type="write")
```

### Adım 3: Kodu Uygula ve Doğrula
- Görevin açıklamasında (`description`) belirtilen kesin dosya ve satırları düzenle.
- İlgili birim testlerini veya uçtan uca doğrulama komutunu çalıştır.
- İlerleme kaydettikçe `task_update(task_id="task_xxx", progress=70)` ile web panelindeki barı güncelle.

### Adım 4: Görevi Bitir ve Kilidi Çöz
```python
task_update(task_id="task_xxx", status="done", progress=100, notes="Metinler i18n anahtarına çevrildi ve test edildi.")
file_lock_release(file_path="src/components/Login.vue", agent_id="worker-1")
```

### Adım 5: Bekleme veya Sonlanma
Eğer `task_list(status="approved")` boş dönerse:
1. `task_summary()` çağır.
2. `pending_approval > 0` ise kullanıcıya bildir:
   > ⏳ **Bilgi:** Şu anda onaylanmış aktif görev bulunmamaktadır, ancak web panelinde onay bekleyen `{pending_approval}` adet görev vardır. Web panelinden (`http://localhost:8321`) görevleri onaylamanızı bekliyorum.
3. Yeni onay gelene kadar bekleme modunda kal.
