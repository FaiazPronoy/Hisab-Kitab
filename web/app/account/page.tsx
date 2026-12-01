"use client";
import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useSystem } from "@/components/Demo";
import { useSession } from "@/components/Shell";
import { Button, Note, PageTitle, Sheet, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

export default function Account() {
  const { t } = useLang();
  const session = useSession();
  const sys = useSystem();
  const [now, setNow] = useState("");
  const [next, setNext] = useState("");
  const save = useMutation({
    mutationFn: () => api("/auth/password", { method: "POST", body: JSON.stringify({ current: now, new: next }) }),
    onSuccess: () => { setNow(""); setNext(""); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  if (!session) return null;
  return (
    <>
      <PageTitle title={session.name} />
      <div className="grid max-w-3xl gap-6">
        <Sheet title={t("Account", "অ্যাকাউন্ট")}>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 px-4 py-4 text-sm">
            <dt className="text-muted">{t("Username", "ইউজারনেম")}</dt><dd className="num">{session.username}</dd>
            <dt className="text-muted">{t("Role", "ভূমিকা")}</dt>
            <dd>{session.role === "approver" ? t("Approver", "অনুমোদনকারী") : t("Clerk", "ক্লার্ক")}{session.is_admin ? t(", admin", ", অ্যাডমিন") : ""}</dd>
            <dt className="text-muted">{t("Approval limit", "অনুমোদনের সীমা")}</dt>
            <dd className="num">{session.approval_limit == null ? t("No limit", "সীমা নেই") : session.approval_limit.toLocaleString("en")}</dd>
          </dl>
        </Sheet>
        <Sheet title={t("Change password", "পাসওয়ার্ড বদলান")}>
          {sys.data?.demo_mode ? (
            <p className="px-4 py-4 text-sm text-ink2">{t("Passwords are off in the public demo.", "পাবলিক ডেমোতে পাসওয়ার্ড বন্ধ।")}</p>
          ) : (
            <form onSubmit={submit} className="grid max-w-sm gap-3 px-4 py-4">
              <label className="grid gap-1 text-sm text-ink2">{t("Current password", "বর্তমান পাসওয়ার্ড")}
                <input type="password" autoComplete="current-password" required value={now} onChange={(e) => setNow(e.target.value)} className={inputCls} />
              </label>
              <label className="grid gap-1 text-sm text-ink2">{t("New password, at least 8 characters", "নতুন পাসওয়ার্ড, কমপক্ষে ৮ অক্ষর")}
                <input type="password" autoComplete="new-password" required minLength={8} maxLength={200} value={next} onChange={(e) => setNext(e.target.value)} className={inputCls} />
              </label>
              <Button type="submit" pending={save.isPending} className="justify-self-start">{t("Change password", "পাসওয়ার্ড বদলান")}</Button>
              {save.isError && <p className="text-sm text-failed" role="alert">{(save.error as Error).message}</p>}
              {save.isSuccess && <Note tone="good">{t("Password changed. Other devices are signed out.", "পাসওয়ার্ড বদলেছে। অন্য ডিভাইস থেকে সাইন আউট হয়েছে।")}</Note>}
            </form>
          )}
        </Sheet>
      </div>
    </>
  );
}
