interface SuggestedAnswersProps {
  options: string[];
  onSelect: (option: string) => void;
  disabled?: boolean;
}

export function SuggestedAnswers({ options, onSelect, disabled }: SuggestedAnswersProps) {
  if (!options.length) return null;

  return (
    <div className="border-l border-ink-900">
      {options.map((option) => (
        <button
          key={option}
          onClick={() => onSelect(option)}
          disabled={disabled}
          className="w-full text-left pl-3 pr-2 py-2 text-[13px] font-semibold text-ink-900 hover:bg-canvas-base spring-transition disabled:opacity-40 disabled:cursor-not-allowed"
        >
          {option}
        </button>
      ))}
    </div>
  );
}
