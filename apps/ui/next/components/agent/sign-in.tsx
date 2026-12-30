"use client";

import { Fragment } from "react";
import type { Personal, PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// Draws the methods that the server lists, so a new method needs no change here.
export function SignIn({ ui, api, t }: { ui: PersonalState; api?: Personal; t: Copy }) {
  const { methods = [], busy, error } = ui.auth ?? {};
  return <main className="agent-sign-in">
    <section className="agent-sign-in-card" aria-labelledby="sign-in-title">
      <span className="workbench-logo" aria-hidden="true" />
      <h1 id="sign-in-title">{t.signInTitle}</h1>
      {error && <p role="alert">{t.signInErrors[error] ?? error}</p>}
      {methods.map((method, index) => <Fragment key={method.id}>
        {index > 0 && <div className="agent-sign-in-or">{t.signInOr}</div>}
        {method.id === "guest"
          ? <div className="agent-sign-in-guest">
              <Button type="button" variant="outline" size="lg" disabled={busy} onClick={() => void api?.enterGuest()}>{t.guestEnter}</Button>
              <small>{t.guestHint}</small>
            </div>
          : method.url
          ? <Button type="button" size="lg" disabled={busy} onClick={() => api?.startSignIn(method)}>
              {t.signInWith.replace("{name}", method.label || method.id)}
            </Button>
          : <form onSubmit={event => {
              event.preventDefault();
              const form = event.currentTarget;
              void api?.signIn(String(new FormData(form).get("token") || ""));
              form.reset();
            }}>
              <label htmlFor="sign-in-token">{t.accessToken}</label>
              <Input id="sign-in-token" name="token" type="password" autoComplete="off" required />
              <Button variant={methods.length > 1 ? "outline" : "default"} size="lg" disabled={busy}>
                {busy ? t.pending : t.signIn}
              </Button>
            </form>}
      </Fragment>)}
    </section>
    <label className="agent-language">{t.language}
      <select value={ui.locale} onChange={event => api?.setLocale(event.target.value === "ko" ? "ko" : "en")}>
        <option value="en">English</option><option value="ko">한국어</option>
      </select>
    </label>
  </main>;
}
