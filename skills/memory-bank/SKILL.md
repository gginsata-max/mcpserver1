---
name: memory-bank
description: >-
  Use this skill whenever working in any project to inspect, maintain, query, or update the Memory Bank, progress tracking, decision log, bug history, or feature flags.
---

# Memory Bank Yönetim Rehberi

Bu beceri, projenin merkezi hafızasını (`memory-bank/`) yönetmek, oturum durumunu takip etmek ve MCP araçlarını (`memory-bank`) etkin şekilde kullanmak için uygulanır.

## 1. Oturum Başlangıcı Kontrolü
Her oturum başında veya projeye ilk girildiğinde:
1. `mb_status` aracını çalıştırarak projenin Memory Bank durumunu kontrol edin.
2. Eğer Memory Bank henüz kurulmamışsa `mb_bootstrap_or_migrate` aracını çağırarak projeyi Master Order standartlarına taşıyın.
3. Kullanıcıya tek satırlık net bir oturum özeti verin:
   - **Aşama:** Mevcut geliştirme aşaması
   - **Son Yapılan:** Son tamamlanan görev
   - **Sıradaki İş:** Hemen yapılacak sıradaki görev

## 2. Bellek Dosyaları ve İşlevleri
- `proje.md`: Projenin ne olduğu, hedef kitlesi ve kapsam dışı olanlar.
- `kurallar.md`: Master prompt'un projeye uyarlanmış operasyonel özeti.
- `kod-stili.md`: Python PEP 8 standartları, tip ipuçları ve dosya boyutu limitleri.
- `kutuphaneler.md`: Onaylı kütüphane listesi (`lib_check_or_approve` ile denetlenir).
- `ilerleme.md`: Özellik grupları ve durumları (`mb_update_progress` ile güncellenir).
- `karar-gunlugu.md`: Alınan mimari kararlar (`mb_log_decision` ile eklenir).
- `hata-gunlugu.md`: Çözülen hatalar ve kök sebepleri (`mb_log_error` ile eklenir).
- `ozellik-bayraklari.md`: Tanımlı bayraklar (`mb_manage_feature_flag` ile güncellenir).

## 3. Özellik Tamamlama Döngüsü
Bir özellik grubu tamamlandığında:
1. Uçtan uca testlerin başarılı olduğunu doğrulayın (Veritabanı + Backend API + Ön Yüz + Tarayıcı).
2. `mb_update_progress` aracını kullanarak son yapılan işi ve sıradaki adımı güncelleyin.
3. Çözülen hata varsa `mb_log_error` ile kaydedin.
4. Kullanıcıya 5-6 adımlık elle doğrulama kontrol listesi sunun.
