import * as React from "react"
import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

const Collapsible = ({ children }: { children: React.ReactNode }) => {
  const [open, setOpen] = React.useState(false)
  return (
    <CollapsibleState.Provider value={{ open, setOpen }}>
      <div>{children}</div>
    </CollapsibleState.Provider>
  )
}

const CollapsibleState = React.createContext({ open: false, setOpen: (_next: boolean) => { void _next } })
type ChildProps = React.PropsWithChildren<{ className?: string }>

const CollapsibleTrigger = ({ className, children }: ChildProps) => {
  const { open, setOpen } = React.useContext(CollapsibleState)
  return (
  <button
    type="button"
    aria-expanded={open}
    onClick={() => setOpen(!open)}
    className={cn("flex items-center gap-2 text-sm text-[var(--ix)]", className)}
  >
    {children}
    <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} />
  </button>
  )
}

const CollapsibleContent = ({ className, children }: ChildProps) => {
  const { open } = React.useContext(CollapsibleState)
  if (!open) return null
  return <div className={cn("mt-2", className)}>{children}</div>
}

export { Collapsible, CollapsibleTrigger, CollapsibleContent }
