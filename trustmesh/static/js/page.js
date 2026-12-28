// Small helpers for both pages: making elements, and talking to the server.

export const $ = (id) => document.getElementById(id);

/** Make an element. Everything goes in as text, because agents choose their own names. */
export function make(tag, className = "", ...children) {
  const element = document.createElement(tag);
  element.className = className;
  element.append(...children.filter((child) => child !== null));
  return element;
}

export function button(text, className, onclick) {
  const element = make("button", className, text);
  element.type = "button";
  element.onclick = onclick;
  return element;
}

/** How much the header covers, with some room for the names above the agents. */
export const topOfPicture = () => document.querySelector("header").offsetHeight + 60;

// --- The admin token: the password for the buttons --------------------------------------------

/** The start command opens the site with the token behind the #, which is never sent anywhere. */
function takeTokenFromTheAddress() {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (!token) return;
  sessionStorage.setItem("token", token);
  history.replaceState(null, "", location.pathname);
}
takeTokenFromTheAddress();
addEventListener("hashchange", takeTokenFromTheAddress);  // the link was opened in this same tab

export const token = {
  get: () => sessionStorage.getItem("token") ?? "",
  set: (value) => sessionStorage.setItem("token", value.trim()),
};

/** Ask the server. An error becomes an exception with the server's own words. */
export async function call(path, method = "GET", body = undefined) {
  const answer = await fetch(path, {
    method,
    headers: {"X-Admin-Token": token.get(), "Content-Type": "application/json"},
    body: body && JSON.stringify(body),
  });
  const content = await answer.json();
  if (!answer.ok) {
    const {detail} = content;
    throw new Error(typeof detail === "string" ? detail : detail[0].msg);
  }
  return content;
}
