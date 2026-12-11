// Kept apart from settings.ts because the server also reads it (a server file cannot import React client hooks).
export const KEY = "p2p-settings";
export const darkQuery = "(prefers-color-scheme: dark)";

/** Runs before the first paint so the page never flashes the wrong theme. */
export const THEME_SCRIPT = `try{var s=JSON.parse(localStorage.getItem("${KEY}")||"{}")||{};var d=s.theme==="dark"||(s.theme!=="light"&&matchMedia("${darkQuery}").matches);document.documentElement.dataset.theme=d?"dark":"light"}catch(e){}`;
