// Standalone mode only. The launcher supplies the session in an isolated tab.
(() => {
  const session = sessionStorage.getItem("efw-ota-session");
  document.getElementById("login").hidden = true;
  if (!session) {
    document.getElementById("feedback").textContent = "请在启动器打开的 OTA 演示窗口中访问。";
    return;
  }
  window.otaPanel.init(session);
  window.otaPanel.open();
})();
