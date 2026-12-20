import type { ShelfStatus } from "@/lib/types";

/**
 * Raf adları. Hem istemci bileşeni (ShelfButtons) hem sunucu sayfası (Raflarım) kullanır;
 * bu yüzden "use client" dosyasında değil burada durur: istemci modülünden dışa aktarılan
 * düz bir nesne sunucu bileşeninde gerçek değer değil, istemci referansı olarak gelir.
 */
export const SHELF_LABELS: Record<ShelfStatus, string> = {
  want: "Okuyacağım",
  reading: "Okuyorum",
  read: "Okudum",
};
