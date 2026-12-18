package com.rpgtranslationpatcher.app;

import com.rpgtranslationpatcher.i18n.I18n;

/** Development-only authorization seam. No commercial enforcement yet. */
public final class LicenseManager {
    public record Status(boolean allowed, String message) {}
    public Status check(String feature) { return new Status(true, I18n.t("开发中！敬请期待！")); }
}
