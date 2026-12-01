package com.web2app.template

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.View
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.WindowCompat

class SplashActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_splash)

        val splashColor = try {
            Color.parseColor(BuildConfig.SPLASH_COLOR)
        } catch (_: IllegalArgumentException) {
            Color.parseColor("#0F172A")
        }

        findViewById<View>(R.id.splashRoot).setBackgroundColor(splashColor)
        window.statusBarColor = splashColor
        window.navigationBarColor = splashColor

        val luminance = (0.299 * Color.red(splashColor) +
            0.587 * Color.green(splashColor) +
            0.114 * Color.blue(splashColor))
        val isLightBg = luminance > 160
        WindowCompat.getInsetsController(window, window.decorView).isAppearanceLightStatusBars = isLightBg

        val titleView = findViewById<TextView>(R.id.splashAppName)
        titleView.text = BuildConfig.APP_TITLE
        titleView.setTextColor(if (isLightBg) Color.parseColor("#0F172A") else Color.WHITE)

        Handler(Looper.getMainLooper()).postDelayed({
            startActivity(Intent(this, MainActivity::class.java))
            finish()
        }, 900L)
    }
}
