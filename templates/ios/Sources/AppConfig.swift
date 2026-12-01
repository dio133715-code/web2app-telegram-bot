import UIKit

enum AppConfig {
    static let websiteURL = "__WEBSITE_URL__"
    static let appName = "__APP_NAME__"
    static let bundleIdentifier = "__BUNDLE_IDENTIFIER__"
    static let splashHexColor = "__SPLASH_COLOR__"
    static let orientation = "__ORIENTATION__"
    static let jsEnabled: Bool = __JS_ENABLED__
    static let pullToRefresh: Bool = __PULL_TO_REFRESH__
}

extension UIColor {
    convenience init(hex: String) {
        let cleaned = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        var rgbValue: UInt64 = 0
        Scanner(string: cleaned).scanHexInt64(&rgbValue)
        let r = CGFloat((rgbValue & 0xFF0000) >> 16) / 255.0
        let g = CGFloat((rgbValue & 0x00FF00) >> 8) / 255.0
        let b = CGFloat(rgbValue & 0x0000FF) / 255.0
        self.init(red: r, green: g, blue: b, alpha: 1.0)
    }

    var isLight: Bool {
        var r: CGFloat = 0, g: CGFloat = 0, b: CGFloat = 0, a: CGFloat = 0
        getRed(&r, green: &g, blue: &b, alpha: &a)
        let luminance = 0.299 * r + 0.587 * g + 0.114 * b
        return luminance > 0.62
    }
}
