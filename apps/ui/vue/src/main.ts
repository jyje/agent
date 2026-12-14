import { createApp } from "vue";
import App from "./App.vue";
import Gallery from "./components/agent/Gallery.vue";
import "./style.css";

const { pathname, searchParams } = new URL(window.location.href);
const showGallery = /^\/gallery\/?$/.test(pathname) || ["gallery", "workflow-gallery"].includes(searchParams.get("view") ?? "");
createApp(showGallery ? Gallery : App).mount("#app");

if (showGallery) document.title = "Gallery | Agent Orbit";
