INSERT INTO Diseases (Disease_Name, Symptoms, Mortality_Rate)
VALUES ('Demo respiratory illness', 'Synthetic training record', 1.25);
SET @demo_disease = LAST_INSERT_ID();
INSERT INTO Patients (Name, Age, Gender, Address, Disease_ID, Status)
VALUES ('Demo Patient A', 32, 'Other', 'Fictional District', @demo_disease, 'Recovered');
INSERT INTO Outbreaks (Disease_ID, Location, Start_Date, Number_of_Cases, Fatality_Rate)
VALUES (@demo_disease, 'Fictional District', '2025-01-15', 12, 0.00);
SET @demo_outbreak = LAST_INSERT_ID();
INSERT INTO Resources (Type, Location, Quantity, Allocated)
VALUES ('Protective equipment kits', 'Demo Warehouse', 100, 15);
INSERT INTO Resource_Allocation (Resource_ID, Outbreak_ID, Quantity_Allocated)
VALUES (LAST_INSERT_ID(), @demo_outbreak, 15);
