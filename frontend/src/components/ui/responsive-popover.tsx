import * as React from "react"
import { cn } from "cn"

import {
  Popover,
  PopoverContent,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet"
import { useIsMobile } from "@/hooks/use-mobile"

type ResponsivePopoverContextValue = {
  isMobile: boolean
}

const ResponsivePopoverContext =
  React.createContext<ResponsivePopoverContextValue | null>(null)

type ResponsivePopoverProps = {
  open?: boolean
  defaultOpen?: boolean
  onOpenChange?: (open: boolean) => void
  children: React.ReactNode
}

function ResponsivePopover({
  open,
  defaultOpen,
  onOpenChange,
  children,
}: ResponsivePopoverProps) {
  const isMobile = useIsMobile()

  return (
    <ResponsivePopoverContext.Provider value={{ isMobile }}>
      {isMobile ? (
        <Sheet open={open} defaultOpen={defaultOpen} onOpenChange={onOpenChange}>
          {children}
        </Sheet>
      ) : (
        <Popover
          open={open}
          defaultOpen={defaultOpen}
          onOpenChange={onOpenChange}
        >
          {children}
        </Popover>
      )}
    </ResponsivePopoverContext.Provider>
  )
}

function useResponsivePopoverContext() {
  const context = React.useContext(ResponsivePopoverContext)
  if (!context) {
    throw new Error(
      "ResponsivePopover components must be used within ResponsivePopover.",
    )
  }
  return context
}

type ResponsivePopoverTriggerProps = {
  render: React.ReactElement
  children?: React.ReactNode
}

function ResponsivePopoverTrigger(props: ResponsivePopoverTriggerProps) {
  const { isMobile } = useResponsivePopoverContext()
  return isMobile ? <SheetTrigger {...props} /> : <PopoverTrigger {...props} />
}

type ResponsivePopoverContentProps = {
  align?: React.ComponentProps<typeof PopoverContent>["align"]
  alignOffset?: React.ComponentProps<typeof PopoverContent>["alignOffset"]
  side?: React.ComponentProps<typeof PopoverContent>["side"]
  sideOffset?: React.ComponentProps<typeof PopoverContent>["sideOffset"]
  className?: string
  children?: React.ReactNode
  title?: React.ReactNode
  mobileClassName?: string
}

function ResponsivePopoverContent({
  align,
  alignOffset,
  side,
  sideOffset,
  className,
  mobileClassName,
  title,
  children,
}: ResponsivePopoverContentProps) {
  const { isMobile } = useResponsivePopoverContext()

  if (isMobile) {
    return (
      <SheetContent
        side="bottom"
        className={cn(
          "max-h-[85dvh] w-full overflow-y-auto rounded-t-xl p-4 pb-[max(1rem,env(safe-area-inset-bottom))]",
          mobileClassName,
        )}
      >
        {title != null && (
          <SheetHeader className="p-0">
            <SheetTitle className="pr-10">{title}</SheetTitle>
          </SheetHeader>
        )}
        {children}
      </SheetContent>
    )
  }

  return (
    <PopoverContent
      align={align}
      alignOffset={alignOffset}
      side={side}
      sideOffset={sideOffset}
      className={className}
    >
      {title != null && (
        <PopoverHeader>
          <PopoverTitle>{title}</PopoverTitle>
        </PopoverHeader>
      )}
      {children}
    </PopoverContent>
  )
}

export {
  ResponsivePopover,
  ResponsivePopoverContent,
  ResponsivePopoverTrigger,
}
