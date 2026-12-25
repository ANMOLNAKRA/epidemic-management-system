CREATE TABLE Diseases (
    Disease_ID INT PRIMARY KEY AUTO_INCREMENT,
    Disease_Name VARCHAR(100) NOT NULL,
    Symptoms TEXT NOT NULL,
    Mortality_Rate DECIMAL(5,2) NOT NULL,
    CHECK (Mortality_Rate BETWEEN 0 AND 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Patients (
    Patient_ID INT PRIMARY KEY AUTO_INCREMENT,
    Name VARCHAR(100) NOT NULL,
    Age INT NOT NULL,
    Gender ENUM('Male', 'Female', 'Other') NOT NULL,
    Address TEXT NOT NULL,
    Disease_ID INT NOT NULL,
    Status ENUM('Infected', 'Recovered', 'Deceased') NOT NULL,
    CHECK (Age BETWEEN 0 AND 150),
    FOREIGN KEY (Disease_ID) REFERENCES Diseases(Disease_ID) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Outbreaks (
    Outbreak_ID INT PRIMARY KEY AUTO_INCREMENT,
    Disease_ID INT NOT NULL,
    Location VARCHAR(100) NOT NULL,
    Start_Date DATE NOT NULL,
    End_Date DATE,
    Number_of_Cases INT NOT NULL DEFAULT 0,
    Fatality_Rate DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    CHECK (Number_of_Cases >= 0),
    CHECK (Fatality_Rate BETWEEN 0 AND 100),
    CHECK (End_Date IS NULL OR End_Date >= Start_Date),
    FOREIGN KEY (Disease_ID) REFERENCES Diseases(Disease_ID) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Resources (
    Resource_ID INT PRIMARY KEY AUTO_INCREMENT,
    Type VARCHAR(100) NOT NULL,
    Location VARCHAR(100) NOT NULL,
    Quantity INT NOT NULL,
    Allocated INT NOT NULL,
    CHECK (Quantity >= 1),
    CHECK (Allocated BETWEEN 0 AND Quantity)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Resource_Allocation (
    Allocation_ID INT PRIMARY KEY AUTO_INCREMENT,
    Resource_ID INT NOT NULL,
    Outbreak_ID INT NOT NULL,
    Quantity_Allocated INT NOT NULL,
    CHECK (Quantity_Allocated >= 1),
    FOREIGN KEY (Resource_ID) REFERENCES Resources(Resource_ID) ON DELETE CASCADE,
    FOREIGN KEY (Outbreak_ID) REFERENCES Outbreaks(Outbreak_ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Users (
    User_ID INT PRIMARY KEY AUTO_INCREMENT,
    Role ENUM('Admin', 'Healthcare Worker', 'Analyst') NOT NULL,
    Name VARCHAR(100) NOT NULL,
    Email VARCHAR(100) NOT NULL UNIQUE,
    Password VARCHAR(255) NOT NULL,
    Is_Active BOOLEAN NOT NULL DEFAULT TRUE,
    Auth_Version INT NOT NULL DEFAULT 1
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE Audit_Events (
    Event_ID BIGINT PRIMARY KEY AUTO_INCREMENT,
    Actor_User_ID INT,
    Action VARCHAR(64) NOT NULL,
    Target_Type VARCHAR(32) NOT NULL,
    Target_ID INT NOT NULL,
    Occurred_At TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_audit_occurred (Occurred_At),
    FOREIGN KEY (Actor_User_ID) REFERENCES Users(User_ID) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
