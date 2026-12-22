// Create a blank Power Query query, name it LoadCsv, and paste in Advanced Editor.
// Call with folder path and filename, then assign column types explicitly.
(FolderPath as text, FileName as text) as table =>
let
    Raw = Csv.Document(File.Contents(FolderPath & "/" & FileName), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars=true])
in
    Headers
