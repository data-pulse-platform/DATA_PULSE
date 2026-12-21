export default function StatCard({ label, value = "—", detail, tone = "lavender" }) {
  const tones = {
    lavender: "bg-lavender/40",
    sage: "bg-sage",
    sky: "bg-sky",
  };

  return (
    <section className="rounded-xl border border-zinc-200 bg-white p-5">
      <div className={`mb-5 h-1 w-10 rounded-full ${tones[tone] ?? tones.lavender}`} />
      <p className="text-sm font-500 text-zinc-500">{label}</p>
      <p className="mt-2 text-3xl font-700 tracking-tight text-ink">{value}</p>
      {detail && <p className="mt-2 text-xs text-zinc-400">{detail}</p>}
    </section>
  );
}
