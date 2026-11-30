import { useId, useState } from "react";
import * as Select from "@radix-ui/react-select";
import { Check, ChevronDown, ChevronUp } from "lucide-react";
import "./glass-menu.css";

interface Props {
  label: string;
  value: string;
  options: readonly { value: string; label: string }[];
  onChange: (value: string) => void;
  placeholder?: string;
  required?: boolean;
  disabled?: boolean;
}

export function GlassSelect({ label, value, options, onChange, placeholder, required, disabled }: Props) {
  const labelId = useId();
  const [trigger, setTrigger] = useState<HTMLButtonElement | null>(null);
  return (
    <div className="glass-select">
      <Select.Root value={value} onValueChange={onChange} disabled={disabled} required={required}>
        <Select.Trigger ref={setTrigger} aria-label={label} className="glass-select-trigger">
          <span className="glass-select-caption">{label}</span>
          <span className="glass-select-value"><Select.Value placeholder={placeholder} /></span>
          <Select.Icon asChild><ChevronDown size={15} aria-hidden /></Select.Icon>
        </Select.Trigger>
        <Select.Portal container={trigger?.closest("dialog") ?? undefined}>
          <Select.Content className="glass-menu-surface glass-select-menu" position="popper"
            align="start" sideOffset={6} collisionPadding={10} aria-labelledby={labelId}>
            <Select.ScrollUpButton className="glass-select-scroll"><ChevronUp size={16} /></Select.ScrollUpButton>
            <Select.Viewport className="glass-select-viewport">
              <Select.Group>
                <Select.Label id={labelId} className="glass-menu-label">{label}</Select.Label>
                {options.map((option) => (
                  <Select.Item className="glass-select-item" value={option.value} key={option.value}>
                    <Select.ItemText>{option.label}</Select.ItemText>
                    <Select.ItemIndicator><Check size={15} aria-hidden /></Select.ItemIndicator>
                  </Select.Item>
                ))}
              </Select.Group>
            </Select.Viewport>
            <Select.ScrollDownButton className="glass-select-scroll"><ChevronDown size={16} /></Select.ScrollDownButton>
          </Select.Content>
        </Select.Portal>
      </Select.Root>
    </div>
  );
}
