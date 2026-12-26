// The header's Places tab, for a guest: the owner's places ("Carl's Places", read-only) and
// their own ("Zbigniew's Places", /places/mine).
(async () => {
  const tab = document.querySelector('header.tabs a.tab[href="/places"]');
  if (!tab) return;
  const r = await fetch("/api/me");
  if (!r.ok) return;
  const me = await r.json();
  if (!me.guest) return;
  const name = n => { const s = (n || "").split("@")[0]; return s.charAt(0).toUpperCase() + s.slice(1); };
  tab.textContent = `${name(me.owner)}'s Places`;
  const mine = document.createElement("a");
  mine.className = "tab";
  mine.href = "/places/mine";
  mine.textContent = `${name(me.user)}'s Places`;
  tab.after(mine);
  if (location.pathname === "/places/mine") {
    tab.classList.remove("here");
    mine.classList.add("here");
  }
})();
