import type { components } from './schema'

type Schemas = components['schemas']
export type Session = Schemas['Session']
export type User = Schemas['User']
export type Book = Schemas['Book']
export type BookDetail = Schemas['BookDetail']
export type Chapter = Schemas['Chapter']
export type Block = Schemas['Block']
export type Mark = Schemas['Mark']
export type Job = Schemas['Job']
export type Highlight = Schemas['Highlight']
export type Bookmark = Schemas['Bookmark']
export type Word = Schemas['Word']
export type AskState = Schemas['AskState']
export type Turn = Schemas['Turn']
export type SearchHit = Schemas['SearchHit']
export type Colour = Highlight['colour'] & string

export interface Place {
  bid: string
  offset: number
}
