/**
 * Sunucu bileşenleri için derleme (sayfa üretimi) anı. Statik dışa aktarımda bu kod yalnız derlemede çalışır;
 * tarayıcıya giden ``builtAt`` bu değerdir. İstemci bileşenlerinde KULLANMA (bkz. components/DataDate.tsx).
 */
export const buildTime = (): number => Date.now();
