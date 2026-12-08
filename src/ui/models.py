from PySide6.QtCore import QAbstractTableModel, Qt

class PandasModel(QAbstractTableModel):
    def __init__(self, data_list, display_cols=None):
        super().__init__()
        self._data = data_list
        if display_cols:
            self._headers = display_cols
        elif self._data:
            self._headers = list(self._data[0].keys())
        else:
            self._headers = []

    def rowCount(self, parent=None):
        return len(self._data)

    def columnCount(self, parent=None):
        return len(self._headers)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        
        if role in (Qt.DisplayRole, Qt.EditRole):
            row_data = self._data[index.row()]
            col_name = self._headers[index.column()]
            return str(row_data.get(col_name, ""))
        
        # Optional: Add text alignment
        if role == Qt.TextAlignmentRole:
            return Qt.AlignLeft | Qt.AlignVCenter
            
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return super().flags(index)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self._headers[section]
        if role == Qt.DisplayRole and orientation == Qt.Vertical:
            return str(section + 1)
        return None
