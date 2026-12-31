import { cn } from "cn"

import { useModulesUsing } from "@/hooks/use-modules-using"

import { getSlotRegistrations, SLOT_USES, type SlotName, type SlotProps } from "./slot-manager"

type Props<N extends SlotName> = SlotProps[N] & { name: N; className?: string }

/**
 * Renders the components registered for a slot by enabled modules whose module.json lists the slot's
 * "uses" value, or nothing if there are none.
 */
export default function Slot<N extends SlotName>({ name, className, ...props }: Props<N>) {
  const enabledModules = useModulesUsing(SLOT_USES[name])
  const registrations = getSlotRegistrations(name).filter(({ module }) => enabledModules.includes(module))
  if (registrations.length === 0) return null

  return (
    <div className={cn("grid gap-4", className)}>
      {registrations.map(({ module, component: Component }) => (
        <Component key={module} {...(props as unknown as SlotProps[N])} />
      ))}
    </div>
  )
}
