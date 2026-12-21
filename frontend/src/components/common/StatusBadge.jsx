const styles = {
  neutral: "border-zinc-200 bg-zinc-50 text-zinc-600",
  passed: "border-[#C8DABF] bg-sage text-[#4B6441]",
  warning: "border-[#E2D6A9] bg-[#F7F2D9] text-[#76662C]",
  failed: "border-[#E3C0C0] bg-[#F8EAEA] text-[#8B4545]",
  placeholder: "border-[#C8BDE1] bg-lavender/30 text-[#65558A]",
};

export default function StatusBadge({ children, tone = "neutral" }) {
  return (
    <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-600 ${styles[tone] ?? styles.neutral}`}>
      {children}
    </span>
  );
}
