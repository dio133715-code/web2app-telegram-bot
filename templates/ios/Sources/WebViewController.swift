import UIKit
import WebKit

class WebViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {

    private var webView: WKWebView!
    private let progressView = UIProgressView(progressViewStyle: .default)
    private let loadingSpinner = UIActivityIndicatorView(style: .large)
    private let refreshControl = UIRefreshControl()
    private let offlineView = UIStackView()
    private var primaryHost: String = ""
    private var progressObservation: NSKeyValueObservation?

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .white
        primaryHost = URL(string: AppConfig.websiteURL)?.host?.lowercased() ?? ""

        configureWebView()
        configureProgressBar()
        configureSpinner()
        configureOfflineOverlay()
        loadInitialWebsite()
    }

    private func configureWebView() {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true

        let webpagePrefs = WKWebpagePreferences()
        webpagePrefs.allowsContentJavaScript = AppConfig.jsEnabled
        config.defaultWebpagePreferences = webpagePrefs

        webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.isOpaque = false
        webView.backgroundColor = .white
        webView.allowsBackForwardNavigationGestures = true
        webView.translatesAutoresizingMaskIntoConstraints = false

        if AppConfig.pullToRefresh {
            refreshControl.addTarget(self, action: #selector(handlePullToRefresh), for: .valueChanged)
            webView.scrollView.refreshControl = refreshControl
        }

        view.addSubview(webView)
        NSLayoutConstraint.activate([
            webView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            webView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])

        progressObservation = webView.observe(\.estimatedProgress, options: [.new]) { [weak self] webView, _ in
            guard let self = self else { return }
            let progress = Float(webView.estimatedProgress)
            self.progressView.setProgress(progress, animated: true)
            self.progressView.isHidden = progress >= 1.0
        }
    }

    private func configureProgressBar() {
        progressView.tintColor = UIColor(hex: AppConfig.splashHexColor)
        progressView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(progressView)

        NSLayoutConstraint.activate([
            progressView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            progressView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            progressView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            progressView.heightAnchor.constraint(equalToConstant: 3),
        ])
    }

    private func configureSpinner() {
        loadingSpinner.color = UIColor(hex: AppConfig.splashHexColor)
        loadingSpinner.hidesWhenStopped = true
        loadingSpinner.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(loadingSpinner)

        NSLayoutConstraint.activate([
            loadingSpinner.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            loadingSpinner.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
    }

    private func configureOfflineOverlay() {
        offlineView.axis = .vertical
        offlineView.alignment = .center
        offlineView.spacing = 12
        offlineView.isHidden = true
        offlineView.translatesAutoresizingMaskIntoConstraints = false

        let titleLabel = UILabel()
        titleLabel.text = "Gagal Memuat Halaman"
        titleLabel.font = UIFont.systemFont(ofSize: 20, weight: .bold)
        titleLabel.textColor = .black

        let subtitleLabel = UILabel()
        subtitleLabel.text = "Periksa koneksi internet Anda lalu coba muat ulang."
        subtitleLabel.font = UIFont.systemFont(ofSize: 14)
        subtitleLabel.textColor = .darkGray
        subtitleLabel.numberOfLines = 0
        subtitleLabel.textAlignment = .center

        let retryBtn = UIButton(type: .system)
        retryBtn.setTitle("Coba Lagi", for: .normal)
        retryBtn.titleLabel?.font = UIFont.systemFont(ofSize: 16, weight: .semibold)
        retryBtn.addTarget(self, action: #selector(handleRetry), for: .touchUpInside)

        offlineView.addArrangedSubview(titleLabel)
        offlineView.addArrangedSubview(subtitleLabel)
        offlineView.addArrangedSubview(retryBtn)

        view.addSubview(offlineView)
        NSLayoutConstraint.activate([
            offlineView.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            offlineView.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            offlineView.leadingAnchor.constraint(greaterThanOrEqualTo: view.leadingAnchor, constant: 24),
            offlineView.trailingAnchor.constraint(lessThanOrEqualTo: view.trailingAnchor, constant: -24),
        ])
    }

    private func loadInitialWebsite() {
        guard let url = URL(string: AppConfig.websiteURL) else {
            showOffline(true)
            return
        }
        showOffline(false)
        loadingSpinner.startAnimating()
        webView.load(URLRequest(url: url))
    }

    private func showOffline(_ visible: Bool) {
        offlineView.isHidden = !visible
        webView.isHidden = visible
    }

    @objc private func handlePullToRefresh() {
        webView.reload()
    }

    @objc private func handleRetry() {
        if webView.url == nil {
            loadInitialWebsite()
        } else {
            showOffline(false)
            loadingSpinner.startAnimating()
            webView.reload()
        }
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }

        let scheme = url.scheme?.lowercased() ?? ""
        if scheme != "http" && scheme != "https" {
            UIApplication.shared.open(url)
            decisionHandler(.cancel)
            return
        }

        if navigationAction.navigationType == .linkActivated,
           let host = url.host?.lowercased(),
           !primaryHost.isEmpty,
           host != primaryHost,
           !host.hasSuffix(".\(primaryHost)") {
            UIApplication.shared.open(url)
            decisionHandler(.cancel)
            return
        }

        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        refreshControl.endRefreshing()
        loadingSpinner.stopAnimating()
        showOffline(false)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        refreshControl.endRefreshing()
        loadingSpinner.stopAnimating()
        if (error as NSError).code != NSURLErrorCancelled {
            showOffline(true)
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        refreshControl.endRefreshing()
        loadingSpinner.stopAnimating()
        if (error as NSError).code != NSURLErrorCancelled {
            showOffline(true)
        }
    }
}
