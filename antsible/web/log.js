// The full-page log now lives on the run page, which shows only its log when asked, so that it
// has every log control. This page keeps old links working.

const address = new URLSearchParams(location.search);
address.set("full", "1");
location.replace(`run.html?${address}${location.hash}`);
