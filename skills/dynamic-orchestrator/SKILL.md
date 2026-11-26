---
name: dynamic-orchestrator
description: Dinamik çoklu alt ajan orkestrasyonu, paralel okuma/denetleme (fan-out), faz bazlı ajan sonlandırma (lifecycle cleanup), çakışmasız kod üretimi (collision guard) ve MCP Blackboard koordinasyon protokolü.
---

# Dinamik Alt Ajan Orkestrasyonu & MCP Blackboard Protokolü

Bu beceri, karmaşık veya büyük ölçekli görevlerde ana ajanın birden fazla alt ajanı paralel olarak koordine etmesini, token bağlamını (context) temiz tutmasını ve çakışmasız kod üretmesini sağlar.

---

## 1. Alt Ajan Yaşam Döngüsü (Lifecycle Phases)

```mermaid
flowchart LR
    P1[Faz 1: Fan-Out Okuma & Denetim] -->|Bulguları MCP'ye Yaz| BB[(MCP Blackboard)]
    BB -->|kill_all: 7 Ajanı Kapat| P2[Faz 2: Bağlam Temizliği]
    P2 -->|Çakışma Kontrolü| P3[Faz 3: Çakışmasız Kod Üretimi]
    P3 -->|file_lock_acquire / release| P4[Faz 4: Uçtan Uca Doğrulama]
```

### Aşama 1: Paralel Okuma & Analiz (Fan-Out Reading)
1. **Görev Dilimleme:** Ana ajan büyük kod tabanını veya dokümanları modüllere böler (örn. `auth`, `catalog`, `api`, `docs`).
2. **Alt Ajan Açma:** 3-5 adet hafif/hızlı okuyucu alt ajan açılır (`invoke_subagent`).
3. **Blackboard'a Yazma:** Alt ajanlar okuma ve denetim bulgularını ana ajanın bağlamına yığmaz; `blackboard_post(agent_id, topic, findings)` MCP aracıyla doğrudan SQLite veritabanına işler.

### Aşama 2: Faz Sonu Kapatma ve Bağlam Temizliği (Context Release)
1. Tüm okuyucu/denetçi alt ajanlar işini tamamladığında, ana ajan `blackboard_get` ile özet durumu okur.
2. Açılmış olan analiz alt ajanları `manage_subagents(Action="kill_all")` ile tamamen sonlandırılır.
3. Böylece bağlam penceresinde binlerce satırlık gereksiz okuma yükü tutulmaz, token maliyeti ve yavaşlama önlenir.

---

## 2. Çakışma Koruması (Collision Guard & Concurrency Control)

Kod yazma aşamasında paralel çalışan ajanların aynı dosyalara çakışan müdahalelerde bulunması kesinlikle engellenir:

1. **Dosya Kilidi Alma Zorunluluğu:**
   - Kod yazacak herhangi bir ajan, bir dosyayı değiştirmeden önce:
     `file_lock_acquire(agent_id, file_path, lock_type="write")`
     aracını çağırmalıdır.
2. **Çakışma Protokolü (Conflict Resolution):**
   - Kilit başarıyla alınırsa (`acquired: True`): Ajan dosyayı düzenler.
   - Dosya zaten başka bir ajan tarafından kilitliyse (`acquired: False`):
     - **Tekil Yazıcı (Single Writer) Kuralı Devreye Girer:**
     - Çakışan ikinci yazıcı ajan derhal yazma işlemini durdurur.
     - Koordinatör yazıcı sayısını 1'e düşürür; diğer ajanlar yalnızca okuma/test/denetim rolünde kalır.
3. **Kilit Bırakma:**
   - Yazma ve test tamamlandığında `file_lock_release(agent_id, file_path)` çağrılır.
   - Ajan sonlandırıldığında tuttuğu tüm kilitler SQLite seviyesinde otomatik temizlenir.

---

## 3. MCP Araçları Referans Tablosu

Araç | Açıklama | Kullanım Yeri
:--- | :--- | :---
`subagent_register` | Ajanı role ve görev açıklamasıyla MCP'ye kaydeder. | Ajan başlarken
`subagent_update` | Ajanın durumunu günceller (`active`, `completed`, `terminated`). | Görev bitiminde
`subagent_list` | Kayıtlı tüm alt ajanları ve anlık durumlarını listeler. | Koordinatör izlerken
`file_lock_acquire` | Dosya üzerinde tekil yazma kilidi talep eder (Çakışma koruması). | Dosya düzenlemeden önce
`file_lock_release` | Alınan dosya kilidini serbest bırakır. | Düzenleme ve test bitince
`file_locks_list` | Şu an kilitli olan tüm dosyaları listeler. | Koordinatör kontrolünde
`blackboard_post` | Bulguları, analizleri veya ortak durumu panoya yazar. | Okuma/denetim alt ajanları
`blackboard_get` | Panodaki bulguları ve paylaşılan durumları çeker. | Koordinatör ve alt ajanlar

---

## 4. Web Paneli Canlı Takibi

Tüm alt ajanlar, kilitli dosyalar ve Blackboard mesaj akışı `http://localhost:8321` adresindeki **"🤖 Canlı Ajanlar & Blackboard"** sekmesinden anlık olarak izlenebilir.
Gerektiğinde acil durumlar için arayüzdeki **"🚨 Tüm Kilitleri Sıfırla"** butonu kullanılabilir.
