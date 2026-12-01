import { describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Badge } from './Badge.jsx'
import { Button } from './Button.jsx'
import { Card } from './Card.jsx'
import { FactBadge } from './FactBadge.jsx'
import { Field } from './Field.jsx'
import { PageHeader } from './PageHeader.jsx'
import { SegmentedControl } from './SegmentedControl.jsx'
import { Sheet } from './Sheet.jsx'
import { Skeleton } from './Skeleton.jsx'
import { Async, ComingSoon, Empty, ErrorState, Loading } from './States.jsx'
import { ToastProvider } from './Toast.jsx'
import { useToast } from './toastContext.js'

describe('Button', () => {
  it('defaults to a secondary type=button and forwards props', async () => {
    const onClick = vi.fn()
    render(<Button onClick={onClick} aria-label="Go now">Go</Button>)
    const btn = screen.getByRole('button', { name: 'Go now' })
    expect(btn).toHaveAttribute('type', 'button')
    expect(btn).toHaveClass('btn', 'btn--secondary', 'btn--md')
    await userEvent.click(btn)
    expect(onClick).toHaveBeenCalledOnce()
  })

  it('is disabled and shows the busy label while busy', () => {
    render(
      <Button variant="primary" busy busyLabel="Saving…">
        Save
      </Button>,
    )
    const btn = screen.getByRole('button', { name: 'Saving…' })
    expect(btn).toBeDisabled()
    expect(btn).toHaveAttribute('aria-busy', 'true')
    expect(btn).toHaveClass('btn--primary')
  })

  it('renders an icon and block width', () => {
    const { container } = render(
      <Button icon="upload" block size="lg">
        Upload
      </Button>,
    )
    expect(container.querySelector('svg.icon')).toBeInTheDocument()
    expect(screen.getByRole('button')).toHaveClass('btn--block', 'btn--lg')
  })
})

describe('Card and PageHeader', () => {
  it('renders the chosen element and tone', () => {
    render(
      <Card as="aside" tone="sunken" aria-label="Side">
        inside
      </Card>,
    )
    const card = screen.getByRole('complementary', { name: 'Side' })
    expect(card).toHaveClass('card', 'card--sunken')
  })

  it('renders a heading, lede and actions', () => {
    render(
      <PageHeader title="Title" actions={<button>Act</button>}>
        Lede text
      </PageHeader>,
    )
    expect(screen.getByRole('heading', { level: 2, name: 'Title' })).toBeInTheDocument()
    expect(screen.getByText('Lede text')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Act' })).toBeInTheDocument()
  })
})

describe('Badge and FactBadge', () => {
  it('renders a tone class and text', () => {
    render(<Badge tone="accent">focus</Badge>)
    expect(screen.getByText('focus')).toHaveClass('badge', 'badge--accent')
  })

  it.each([
    ['verified', 'Verified'],
    ['unverified', 'Unverified'],
    ['conflict', 'Family members disagree'],
  ])('labels a %s fact', (kind, label) => {
    render(<FactBadge kind={kind} />)
    const badge = screen.getByTitle(label)
    expect(badge).toHaveClass(`badge--${kind}`)
    expect(badge).toHaveTextContent(label)
  })

  it('shows a count with the label kept for screen readers', () => {
    render(<FactBadge kind="verified" count={4} />)
    const badge = screen.getByTitle('Verified')
    expect(badge).toHaveTextContent('4 verified')
    expect(badge.querySelector('.sr-only')).toHaveTextContent('verified')
  })
})

describe('Field', () => {
  it('links the label, hint and error to the control', () => {
    render(
      <Field label="Name" hint="Your first name" error="Required" optional>
        <input />
      </Field>,
    )
    const input = screen.getByLabelText(/Name/)
    expect(input).toHaveAccessibleDescription('Your first name Required')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('(optional)')).toBeInTheDocument()
  })

  it('leaves the control valid without an error', () => {
    render(
      <Field label="Place">
        <input aria-describedby="outside" />
      </Field>,
    )
    const input = screen.getByLabelText('Place')
    expect(input).not.toHaveAttribute('aria-invalid')
    expect(input).toHaveAttribute('aria-describedby', 'outside')
  })
})

describe('SegmentedControl', () => {
  const options = [
    { value: 'a', label: 'Alpha', hint: 'first' },
    { value: 'b', label: 'Beta', icon: 'check' },
  ]

  it('is a radio group that reports the chosen value', async () => {
    const onChange = vi.fn()
    render(<SegmentedControl legend="Pick" options={options} value="a" onChange={onChange} />)
    expect(screen.getByRole('group', { name: 'Pick' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Alpha/ })).toBeChecked()
    await userEvent.click(screen.getByRole('radio', { name: /Beta/ }))
    expect(onChange).toHaveBeenCalledWith('b')
    expect(screen.getByText('first')).toBeInTheDocument()
  })

  it('can hide the legend visually and stack options', () => {
    const { container } = render(
      <SegmentedControl legend="Pick" options={options} value="b" onChange={() => {}} hideLegend layout="stack" />,
    )
    expect(screen.getByText('Pick')).toHaveClass('sr-only')
    expect(container.querySelector('.segmented--stack')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Beta/ }).closest('label')).toHaveClass('is-on')
  })
})

describe('Sheet', () => {
  it('opens as a labelled dialog and closes from the button, Escape and backdrop', async () => {
    const onClose = vi.fn()
    render(
      <Sheet title="Details" onClose={onClose} footer={<span>foot</span>}>
        <p>Body</p>
      </Sheet>,
    )
    const dialog = screen.getByRole('dialog', { name: 'Details' })
    expect(dialog).toHaveAttribute('open')
    expect(screen.getByText('Body')).toBeInTheDocument()
    expect(screen.getByText('foot')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(onClose).toHaveBeenCalledTimes(1)

    act(() => {
      dialog.dispatchEvent(new Event('cancel', { cancelable: true }))
    })
    expect(onClose).toHaveBeenCalledTimes(2)

    await userEvent.click(dialog) // a click on the dialog itself is the backdrop
    expect(onClose).toHaveBeenCalledTimes(3)
    await userEvent.click(screen.getByText('Body'))
    expect(onClose).toHaveBeenCalledTimes(3)
  })

  it('uses showModal when the browser has it and returns focus on close', () => {
    const showModal = vi.fn(function () {
      this.setAttribute('open', '')
    })
    const close = vi.fn(function () {
      this.removeAttribute('open')
    })
    HTMLDialogElement.prototype.showModal = showModal
    HTMLDialogElement.prototype.close = close
    try {
      const opener = document.createElement('button')
      document.body.append(opener)
      opener.focus()
      const { unmount } = render(<Sheet title="T" onClose={() => {}} />)
      expect(showModal).toHaveBeenCalled()
      unmount()
      expect(close).toHaveBeenCalled()
      expect(document.activeElement).toBe(opener)
      opener.remove()
    } finally {
      delete HTMLDialogElement.prototype.showModal
      delete HTMLDialogElement.prototype.close
    }
  })
})

describe('Toast', () => {
  function Trigger({ message, tone }) {
    const toast = useToast()
    return <button onClick={() => toast(message, { tone })}>fire</button>
  }

  it('announces a message, can be dismissed, and expires', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      render(
        <ToastProvider>
          <Trigger message="Saved" />
        </ToastProvider>,
      )
      await user.click(screen.getByText('fire'))
      expect(screen.getByRole('status')).toHaveTextContent('Saved')
      await user.click(screen.getByRole('button', { name: 'Dismiss' }))
      expect(screen.queryByText('Saved')).not.toBeInTheDocument()

      await user.click(screen.getByText('fire'))
      expect(screen.getByText('Saved')).toBeInTheDocument()
      act(() => vi.advanceTimersByTime(5100))
      expect(screen.queryByText('Saved')).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps at most three toasts and styles errors', async () => {
    render(
      <ToastProvider>
        <Trigger message="Oops" tone="danger" />
      </ToastProvider>,
    )
    for (let i = 0; i < 4; i++) await userEvent.click(screen.getByText('fire'))
    expect(screen.getAllByText('Oops')).toHaveLength(3)
    expect(screen.getAllByText('Oops')[0].closest('.toast')).toHaveClass('toast--danger')
  })

  it('is a no-op without a provider', async () => {
    render(<Trigger message="Nobody hears" />)
    await userEvent.click(screen.getByText('fire'))
    expect(screen.queryByText('Nobody hears')).not.toBeInTheDocument()
  })
})

describe('Skeleton', () => {
  it.each([
    ['text', '.skeleton--line', 3],
    ['card', '.skeleton--photo', 2],
    ['block', '.skeleton--block', 2],
  ])('renders %s placeholders hidden from screen readers', (variant, selector, count) => {
    render(<Skeleton variant={variant} count={variant === 'text' ? 1 : 2} lines={3} />)
    const root = screen.getByTestId('skeleton')
    expect(root).toHaveAttribute('aria-hidden', 'true')
    expect(root.querySelectorAll(selector)).toHaveLength(count)
  })
})

describe('States', () => {
  it('Loading announces its label, with a spinner or a skeleton', () => {
    const { rerender } = render(<Loading label="Fetching" />)
    expect(screen.getByRole('status')).toHaveTextContent('Fetching')
    rerender(<Loading label="Fetching" skeleton={{ variant: 'card' }} />)
    expect(screen.getByRole('status')).toHaveTextContent('Fetching')
    expect(screen.getByTestId('skeleton')).toBeInTheDocument()
  })

  it('ErrorState shows the message and retries', async () => {
    const onRetry = vi.fn()
    render(<ErrorState error={new Error('Server down')} onRetry={onRetry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Server down')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalled()
  })

  it('ErrorState accepts a plain string and no retry', () => {
    render(<ErrorState error="plain" />)
    expect(screen.getByRole('alert')).toHaveTextContent('plain')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('Empty and ComingSoon show a title, text and action', () => {
    render(
      <>
        <Empty title="Nothing here" action={<button>Add one</button>}>
          Add something
        </Empty>
        <ComingSoon title="Review" icon="review">
          Soon
        </ComingSoon>
      </>,
    )
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add one' })).toBeInTheDocument()
    expect(screen.getByText('Review is on its way')).toBeInTheDocument()
  })

  it('Async picks loading, error, empty or the children', () => {
    const reload = vi.fn()
    const view = (result) => (
      <Async result={{ reload, ...result }} emptyTitle="None" empty="Nothing yet" loadingLabel="Wait">
        {(data) => <p>got {data.length}</p>}
      </Async>
    )
    const { rerender } = render(view({ loading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Wait')
    rerender(view({ loading: false, error: new Error('bad') }))
    expect(screen.getByRole('alert')).toHaveTextContent('bad')
    rerender(view({ loading: false, data: [] }))
    expect(screen.getByText('None')).toBeInTheDocument()
    rerender(view({ loading: false, data: null }))
    expect(screen.getByText('Nothing yet')).toBeInTheDocument()
    rerender(view({ loading: false, data: [1, 2] }))
    expect(screen.getByText('got 2')).toBeInTheDocument()
  })
})
