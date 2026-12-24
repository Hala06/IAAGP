export class ApiError extends Error {
  constructor(message: string, public status = 0, public problems: string[] = []) {
    super(message)
  }
}
